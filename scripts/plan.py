#!/usr/bin/env python3
"""Pick a week of lunches, diff it against the pantry, emit the shopping list.

    python3 scripts/plan.py                       # pick and write data/plan.json
    python3 scripts/plan.py --dry-run             # print, write nothing
    python3 scripts/plan.py --dishes a,b,c        # force a pick (this is how swap works)
    python3 scripts/plan.py --date 2026-08-03     # plan for another week

Every function here takes plain dicts and returns plain dicts so the checks can
drive it with fixture menus instead of the real one. Nothing reads a file except
`load_*` and `main`.

The rules this file exists to get right, from SPEC.md and VERIFIER.md:

* **Exactly 3 dishes.** Lunches are the sum of their portions, so 5 or 6. Five is
  a valid week, not an error, and the count is always stated.
* **Nutrition is per lunch, weighted by portions** — never a mean across dishes.
  A 1-portion dish weighs half as much as a 2-portion one. Getting this wrong
  produces a plan that passes every other rule and is still wrong.
* **kcal is a gate, protein is not.** If nothing satisfies the kcal band the
  planner says so instead of returning a bad pick. Protein is reported so it can
  be judged; a pick is never rejected for falling under ~50 g.
* **Price never influences selection.** It is summed for reference and that is all.
* **The breakfast/dinner set is reserved.** A lunch ingredient may never draw it
  down. The weekly list is its top-up plus the whole lunch need.
* **Nothing silently disappears.** Every ingredient of every planned dish ends up
  on the list, covered by the pantry, or flagged as unavailable.
"""

import cloud_store
import pantry_model
import argparse
import json
import os
import sys
import tempfile
from datetime import date as date_cls
from itertools import combinations
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data"
PLANS = DATA / "plans"

DISHES_PER_WEEK = 3
KCAL_BAND = (850, 1150)
KCAL_TARGET = 1000
PROTEIN_GUIDELINE = 50          # reported, never a gate

# Selection weights. Price is deliberately absent and must stay absent.
RECENCY_WINDOW = 4              # how many past plans still count against a dish
W_RECENCY = 1.0                 # per plan of recency, per dish — the dominant term
W_CUISINE = 1.0                 # per distinct cuisine in the pick
W_KCAL = 1.0                    # per 100 kcal of per-lunch drift from target
W_PROTEIN = 0.5                 # per 10 g of per-lunch drift from the guideline


class PlanError(Exception):
    """No pick is possible. Raised rather than returning something plausible."""


# ---------------------------------------------------------------- nutrition

def portions_of(dish):
    return int(dish["portions"])


def per_lunch(dishes):
    """Average per lunch, weighted by portions.

    This is the one calculation in the project that is easy to get wrong in a way
    nobody would notice: averaging `per_portion` across the 3 dishes gives a
    different number whenever the dishes have different portion counts, and it
    reads just as plausibly.
    """
    lunches = sum(portions_of(d) for d in dishes)
    if lunches == 0:
        raise PlanError("the picked dishes come to zero lunches")
    kcal = sum(d["per_portion"]["kcal"] * portions_of(d) for d in dishes)
    protein = sum(d["per_portion"]["protein_g"] * portions_of(d) for d in dishes)
    return {
        "lunches": lunches,
        "kcal": round(kcal / lunches, 1),
        "protein_g": round(protein / lunches, 1),
    }


def kcal_ok(value):
    lo, hi = KCAL_BAND
    return lo <= value <= hi


# ---------------------------------------------------------------- selection

def recency_penalty(dish_id, history):
    """History is newest first. Appearing in the latest plan costs the most."""
    for age, plan in enumerate(history[:RECENCY_WINDOW]):
        if any(d["id"] == dish_id for d in plan.get("dishes", [])):
            return (RECENCY_WINDOW - age) * W_RECENCY
    return 0.0


def score(dishes, history):
    """Higher is better. Price is not an input and must never become one."""
    nutrition = per_lunch(dishes)
    cuisines = {d.get("cuisine") for d in dishes}

    variety = len(cuisines) * W_CUISINE
    recent = sum(recency_penalty(d["id"], history) for d in dishes)
    drift = (abs(nutrition["kcal"] - KCAL_TARGET) / 100.0) * W_KCAL
    drift += (abs(nutrition["protein_g"] - PROTEIN_GUIDELINE) / 10.0) * W_PROTEIN

    return variety - recent - drift


def select(menu_dishes, history):
    """Best-scoring trio inside the kcal band, deterministic on ties."""
    if len(menu_dishes) < DISHES_PER_WEEK:
        raise PlanError(
            f"the menu has {len(menu_dishes)} dish(es); a week needs "
            f"{DISHES_PER_WEEK}. Add more dishes with /add-dish.")

    in_band, out_of_band = [], []
    for trio in combinations(menu_dishes, DISHES_PER_WEEK):
        value = per_lunch(trio)["kcal"]
        (in_band if kcal_ok(value) else out_of_band).append((trio, value))

    if not in_band:
        closest = min(out_of_band, key=lambda t: abs(t[1] - KCAL_TARGET))
        lo, hi = KCAL_BAND
        names = ", ".join(d["id"] for d in closest[0])
        raise PlanError(
            f"no combination of 3 dishes lands in the {lo}-{hi} kcal band per lunch. "
            f"The closest is {names} at {closest[1]} kcal per lunch. "
            f"Nothing was picked — adjust the menu rather than the band.")

    # Order the candidates by id first, then take the best score. `max` returns the
    # first of equal maxima, so a tie resolves to the lexicographically smallest
    # trio: an identical menu always yields an identical pick, which both the tests
    # and any attempt to reason about a change depend on.
    in_band.sort(key=lambda t: tuple(d["id"] for d in t[0]))
    best = max(in_band, key=lambda t: score(t[0], history))
    return list(best[0])


# ---------------------------------------------------------------- shopping

def _ingredient_lines(dishes):
    """Every ingredient of every planned dish, summed by name + unit + shop.

    Ingredients with no `buy` block cannot be shopped for and would vanish, so
    they raise instead: silence is the failure mode this milestone rejects.
    """
    lines = {}
    for dish in dishes:
        for component in dish["components"]:
            for ing in component["ingredients"]:
                buy = ing.get("buy")
                if not buy:
                    raise PlanError(
                        f"{dish['id']}: ingredient {ing['name']!r} has no buy amount, "
                        f"so it cannot reach the shopping list")

                flagged = bool(ing.get("flagged"))
                optional = bool(ing.get("to_taste") or ing.get("optional"))
                key = (ing["name"], buy["unit"], ing.get("shop"), flagged)

                line = lines.setdefault(key, {
                    "name": ing["name"],
                    "amount": 0,
                    "unit": buy["unit"],
                    "shop": ing.get("shop"),
                    "dishes": [],
                    "_flagged": flagged,
                    "_optional": optional,
                })
                line["amount"] += buy["amount"]
                # An ingredient optional in one dish and required in another is
                # required: the weaker claim must not win.
                line["_optional"] = line["_optional"] and optional
                if dish["id"] not in line["dishes"]:
                    line["dishes"].append(dish["id"])

    for line in lines.values():
        line["amount"] = round(line["amount"], 2)
    return list(lines.values())


def _available(pantry, name, unit):
    """What the pantry can supply toward a lunch ingredient.

    Only items with **no target** are eligible. An item with a target is part of
    the reserved breakfast/dinner set, and a lunch dish may never draw it down —
    this is the rule the whole diff exists to protect.

    The bridge from a recipe word to a real product is `bought_against`, recorded
    by record-cart at buy time. There is no ingredient registry to consult.
    """
    total, sources = 0, []
    for item in pantry.get("items", []):
        if item.get("cel") is not None:
            continue                                  # reserved, hands off
        if item.get("bought_against") != name:
            continue
        if item.get("pack_unit") != unit:
            continue                                  # not comparable, do not guess
        have = item["qty"] * item["pack_size"]
        if have <= 0:
            continue
        total += have
        sources.append(item["name"])
    return total, sources


def shopping_list(dishes, pantry):
    """Split every planned ingredient into buy / covered / unavailable."""
    if 'staples' in pantry:
        # Shared ingredients use one stock pool, across all explicit aliases.
        grouped = {}
        for line in _ingredient_lines(dishes):
            if line.pop('_optional'):
                line['optional'] = True
            name = pantry_model.key_for(pantry, line['name'])
            key = (name, line['unit'])
            if key not in grouped:
                grouped[key] = {**line, 'name': name, 'amount': 0}
            grouped[key]['amount'] += line['amount']
        for key, minimum in pantry_model.minimums(pantry).items():
            if key not in grouped:
                grouped[key] = {'name': key[0], 'unit': key[1], 'amount': minimum,
                                'shop': None, '_flagged': False}
            else:
                grouped[key]['amount'] = max(grouped[key]['amount'], minimum)
        pools = pantry_model.stock(pantry)
        result = {'lunch': [], 'personal': [], 'covered': [], 'unavailable': [], 'pantry_topup': []}
        for key, line in sorted(grouped.items()):
            flagged = line.pop('_flagged')
            covered = min(line['amount'], pools.get(key, 0))
            pools[key] = pools.get(key, 0) - covered
            need = round(line['amount'] - covered, 2)
            if need <= 0:
                result['covered'].append(line)
                continue
            line['amount'] = need
            target = 'personal' if pantry_model.buy_self(pantry, line['name']) else 'unavailable' if flagged else 'lunch'
            result[target].append(line)
        return result
    to_buy, covered, unavailable = [], [], []

    for line in sorted(_ingredient_lines(dishes), key=lambda l: l["name"].lower()):
        flagged = line.pop("_flagged")
        optional = line.pop("_optional")
        if optional:
            line["optional"] = True

        if flagged:
            # In neither shop. It stays visible: an ingredient the user must
            # source elsewhere is not the same as one they do not need.
            unavailable.append(line)
            continue

        have, sources = _available(pantry, line["name"], line["unit"])
        if have <= 0:
            to_buy.append(line)
        elif have >= line["amount"]:
            line["had"] = {"amount": line["amount"], "from": sources}
            covered.append(line)
        else:
            line["had"] = {"amount": round(have, 2), "from": sources}
            line["amount"] = round(line["amount"] - have, 2)
            to_buy.append(line)

    topup = []
    for item in sorted(pantry.get("items", []), key=lambda i: i["name"].lower()):
        if item.get("cel") is None:
            continue
        short = item["cel"] - item["qty"]
        if short > 0:
            topup.append({
                "name": item["name"],
                "packs": short,
                "pack_size": item["pack_size"],
                "pack_unit": item["pack_unit"],
                "shop": item.get("shop"),
            })

    personal = [l for l in to_buy if pantry_model.buy_self(pantry, l['name'])]
    to_buy = [l for l in to_buy if not pantry_model.buy_self(pantry, l['name'])]
    return {
        "personal": personal,
        "lunch": to_buy,
        "pantry_topup": topup,
        "covered": covered,
        "unavailable": unavailable,
    }


# ---------------------------------------------------------------- assembly

def build_plan(menu, pantry, history, plan_date, dish_ids=None):
    """Assemble a plan. With dish_ids, use exactly those — that is how swap works.

    A forced pick is still measured against the kcal band and still reports
    whether it passed; it is just not rejected. The user asked for it.
    """
    by_id = {d["id"]: d for d in menu["dishes"]}

    if dish_ids is None:
        dishes = select(menu["dishes"], history)
    else:
        if len(dish_ids) != DISHES_PER_WEEK:
            raise PlanError(f"a week is exactly {DISHES_PER_WEEK} dishes, got {len(dish_ids)}")
        if len(set(dish_ids)) != len(dish_ids):
            raise PlanError(f"a dish cannot repeat within a plan: {dish_ids}")
        missing = [i for i in dish_ids if i not in by_id]
        if missing:
            raise PlanError(f"not in the menu: {', '.join(missing)}")
        dishes = [by_id[i] for i in dish_ids]

    nutrition = per_lunch(dishes)
    week_price = sum(d["per_portion"]["price_pln"] * portions_of(d) for d in dishes)

    return {
        "date": plan_date,
        "dishes": [{
            "id": d["id"],
            "name": d["name"],
            "portions": portions_of(d),
            "cuisine": d.get("cuisine"),
            "per_portion": d["per_portion"],
        } for d in dishes],
        "lunches": nutrition["lunches"],
        "per_lunch": {"kcal": nutrition["kcal"], "protein_g": nutrition["protein_g"]},
        "nutrition": {
            "kcal_band": list(KCAL_BAND),
            "kcal_ok": kcal_ok(nutrition["kcal"]),
            "protein_note": "reported, not gated",
        },
        "price_pln": round(week_price, 2),
        "shopping_list": shopping_list(dishes, pantry),
        "generated_at": plan_date,
    }


# ---------------------------------------------------------------- files

def read_json(path):
    if cloud_store.current.get() is not None:
        return cloud_store.read(path)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    """Atomic: temp file in the same directory, fsync, rename over the target."""
    if cloud_store.current.get() is not None:
        cloud_store.write(path, obj)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def load_history(plans_dir=PLANS, exclude_date=None):
    """Past plans, newest first. Filenames are ISO dates, so name order is time order."""
    if cloud_store.current.get() is not None:
        documents = cloud_store.current.get()
        return [documents[name] for name in sorted(documents, reverse=True)
                if name.startswith('plans/') and name.endswith('.json')]
    if not plans_dir.exists():
        return []
    history = []
    for path in sorted(plans_dir.glob("*.json"), reverse=True):
        if exclude_date and path.stem == exclude_date:
            continue
        try:
            history.append(read_json(path))
        except json.JSONDecodeError as e:
            print(f"warning: skipping unreadable {path.name}: {e}", file=sys.stderr)
    return history


def save_plan(plan):
    """Current week and history entry, both written. History is the queryable one."""
    write_json(DATA / "plan.json", plan)
    write_json(PLANS / f"{plan['date']}.json", plan)


# ---------------------------------------------------------------- output

def describe(plan):
    out = []
    n = plan["lunches"]
    out.append(f"Plan na {plan['date']} — {len(plan['dishes'])} dania, {n} "
               f"{'obiad' if n == 1 else 'obiady' if n < 5 else 'obiadów'}")
    for d in plan["dishes"]:
        p = d["per_portion"]
        out.append(f"  {d['name']}  ({d['portions']} porcje, {p['kcal']} kcal, "
                   f"{p['protein_g']} g białka)")

    pl = plan["per_lunch"]
    lo, hi = plan["nutrition"]["kcal_band"]
    verdict = "w celu" if plan["nutrition"]["kcal_ok"] else f"POZA pasmem {lo}-{hi}"
    out.append(f"\nNa obiad: {pl['kcal']} kcal ({verdict}) · "
               f"{pl['protein_g']} g białka (orientacyjnie ~{PROTEIN_GUIDELINE} g)")
    out.append(f"Koszt tygodnia: {plan['price_pln']:.2f} zł (tylko informacyjnie)")

    sl = plan["shopping_list"]
    out.append(f"\nDo kupienia ({len(sl['lunch'])}):")
    for line in sl["lunch"]:
        extra = " (opcjonalnie)" if line.get("optional") else ""
        had = f"  [w domu {line['had']['amount']} {line['unit']}]" if line.get("had") else ""
        out.append(f"  {line['amount']:>8g} {line['unit']:<4} {line['name']}"
                   f" — {line['shop']}{extra}{had}")

    if sl["pantry_topup"]:
        out.append(f"\nUzupełnienie spiżarni ({len(sl['pantry_topup'])}):")
        for line in sl["pantry_topup"]:
            out.append(f"  {line['packs']}× {line['name']} "
                       f"({line['pack_size']:g} {line['pack_unit']}) — {line['shop']}")

    if sl["covered"]:
        out.append(f"\nJuż w domu ({len(sl['covered'])}):")
        for line in sl["covered"]:
            out.append(f"  {line['amount']:g} {line['unit']} {line['name']} "
                       f"← {', '.join(line['had']['from'])}")

    if sl["unavailable"]:
        out.append(f"\nBrak w sklepach ({len(sl['unavailable'])}) — trzeba znaleźć gdzie indziej:")
        for line in sl["unavailable"]:
            out.append(f"  {line['amount']:g} {line['unit']} {line['name']}")

    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", default=date_cls.today().isoformat())
    ap.add_argument("--dishes", help="comma-separated dish ids to force")
    ap.add_argument("--dry-run", action="store_true", help="print without writing")
    args = ap.parse_args()

    menu = read_json(DATA / "menu.json")
    pantry = read_json(DATA / "pantry.json")
    history = load_history(exclude_date=args.date)
    dish_ids = [s.strip() for s in args.dishes.split(",")] if args.dishes else None

    try:
        plan = build_plan(menu, pantry, history, args.date, dish_ids)
    except PlanError as e:
        print(f"Nie ułożono planu: {e}", file=sys.stderr)
        return 1

    print(describe(plan))
    if args.dry_run:
        print("\n(--dry-run: nic nie zapisano)")
    else:
        save_plan(plan)
        print(f"\nZapisano data/plan.json i data/plans/{plan['date']}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
