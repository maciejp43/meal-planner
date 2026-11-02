#!/usr/bin/env python3
"""Record a cart into the pantry, and cook a dish out of it.

    python3 scripts/pantry_ops.py record                 # commit data/cart_pending.json
    python3 scripts/pantry_ops.py cook <dish-id>         # deduct a dish's ingredients
    python3 scripts/pantry_ops.py undo <event-id>        # refund exactly what that cook took
    python3 scripts/pantry_ops.py history

These are the two operations that write **persisted state**, so errors here compound
silently across weeks instead of failing loudly. Two rules follow from that:

* **Validate everything before writing anything.** A malformed staged cart must leave
  both `pantry.json` and `cart_pending.json` exactly as they were. Half-committing is
  worse than not committing.
* **Undo replays stored deltas, it never recomputes them.** A recomputed refund drifts
  the moment a pack size or an ingredient link changes between the cook and the undo,
  and the requirement is that the pantry come back to its *exact* prior state.

Every function takes plain dicts so the checks can drive them with fixtures.
"""

import pantry_model
import argparse
import json
import os
import re
import sys
import tempfile
from datetime import date as date_cls
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data"

PACK_UNITS = {"g", "ml", "szt"}
SHOPS = {"frisco", "kuchnie_swiata", None}


class RecordError(Exception):
    """The staged cart cannot be trusted. Nothing has been written."""


class CookError(Exception):
    """The cook or undo cannot proceed. Nothing has been written."""


# ---------------------------------------------------------------- io

def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, obj):
    """Atomic: temp file in the same directory, fsync, rename over the target."""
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


# This module owns id generation, and `serve.py` imports it from here. It lived in
# serve.py first, but serve now imports this module, and a circular import would have
# silently fallen back to a second copy of the transliteration table — two slug
# functions that agree today and drift later.

# Polish letters have no place in an ASCII slug, but dropping them would collide
# ("łosoś" and "losos"), so transliterate rather than strip.
TRANSLIT = str.maketrans({
    "ą": "a", "ć": "c", "ę": "e", "ł": "l", "ń": "n",
    "ó": "o", "ś": "s", "ź": "z", "ż": "z",
})


def slugify(name):
    s = name.strip().lower().translate(TRANSLIT)
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "item"


def unique_id(base, taken):
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


# ---------------------------------------------------------------- record cart

REQUIRED_ITEM_FIELDS = ("product", "shop", "pack_size", "pack_unit", "qty", "for")


def validate_staged(staged):
    """Every reason the staged cart might be untrustworthy, found before any write."""
    if not isinstance(staged, dict):
        raise RecordError("the staged cart is not a JSON object")
    items = staged.get("items")
    if not isinstance(items, list):
        raise RecordError("the staged cart has no 'items' list")
    if not items:
        raise RecordError("the staged cart holds no items — nothing to record")

    for n, item in enumerate(items):
        where = f"items[{n}] ({item.get('product', '?')!r})"
        if not isinstance(item, dict):
            raise RecordError(f"items[{n}] is not an object")
        for field in REQUIRED_ITEM_FIELDS:
            if field not in item:
                raise RecordError(f"{where}: missing field {field!r}")
        if not str(item["product"]).strip():
            raise RecordError(f"{where}: product name is empty — the pantry must hold the "
                              f"real product, never a blank")
        if item["shop"] not in SHOPS:
            raise RecordError(f"{where}: shop {item['shop']!r} is not a real shop")
        if item["pack_unit"] not in PACK_UNITS:
            raise RecordError(f"{where}: pack_unit {item['pack_unit']!r} not in "
                              f"{sorted(PACK_UNITS)}")
        if isinstance(item["pack_size"], bool) or \
                not isinstance(item["pack_size"], (int, float)) or item["pack_size"] <= 0:
            raise RecordError(f"{where}: pack_size must be a positive number, got "
                              f"{item['pack_size']!r} — a real pack size, not a catalogue value")
        if isinstance(item["qty"], bool) or not isinstance(item["qty"], int) or item["qty"] < 1:
            raise RecordError(f"{where}: qty must be a whole number of packs >= 1, got "
                              f"{item['qty']!r}")
        if item["for"] == "lunch":
            if not str(item.get("bought_against") or "").strip():
                raise RecordError(
                    f"{where}: a lunch item has no bought_against. That link is the only "
                    f"bridge from a recipe word to a real product, so without it neither the "
                    f"next plan's diff nor cook deduction could ever find this item")
        elif item["for"] == "topup":
            if not str(item.get("pantry_item_id") or "").strip():
                raise RecordError(f"{where}: a topup item has no pantry_item_id")
        else:
            raise RecordError(f"{where}: 'for' must be 'lunch' or 'topup', got {item['for']!r}")


def record_cart(pantry, staged, today):
    """Commit the staged cart into the pantry. Returns (pantry, report).

    Recorded lunch items get **no target**, so they never auto-replenish; they are
    rebought only when a plan needs them and stock is short. Top-ups increment the
    reserved row they belong to and keep its target.
    """
    validate_staged(staged)

    pantry = json.loads(json.dumps(pantry))          # never mutate the caller's dict
    by_id = {i["id"]: i for i in pantry["items"]}
    added, bumped = [], []

    for item in staged["items"]:
        if item["for"] == "topup":
            row = by_id.get(item["pantry_item_id"])
            if row is None:
                raise RecordError(
                    f"{item['product']!r} is a top-up for pantry item "
                    f"{item['pantry_item_id']!r}, which does not exist")
            if "remaining" in row:
                row["remaining"] += item["qty"] * row["pack_size"]
            row["qty"] += item["qty"]
            bumped.append((row["id"], item["qty"], row["qty"]))
            continue

        # A lunch item merges into an existing row only when it is the same product in
        # the same pack bought against the same ingredient. Anything else is a new row,
        # because two different products are two different things in the kitchen.
        match = next((i for i in pantry["items"]
                      if i["name"] == item["product"]
                      and pantry_model.key_for(pantry, i.get("bought_against")) == pantry_model.key_for(pantry, item["bought_against"])
                      and i["pack_size"] == item["pack_size"]
                      and i["pack_unit"] == item["pack_unit"]
                      and (i.get("cel") is None or "staples" in pantry)), None)
        if match:
            if "remaining" in match:
                match["remaining"] += item["qty"] * match["pack_size"]
            match["qty"] += item["qty"]
            bumped.append((match["id"], item["qty"], match["qty"]))
            continue

        row = {
            "id": unique_id(slugify(item["product"]), set(by_id)),
            "name": item["product"],
            "shop": item["shop"],
            "pack_size": item["pack_size"],
            "pack_unit": item["pack_unit"],
            "qty": item["qty"],
            "cel": None,                 # recorded items never auto-replenish
            "set": None,
            "bought_against": item["bought_against"],
            "added_at": today,
        }
        pantry["items"].append(row)
        by_id[row["id"]] = row
        added.append(row)

    pantry["updated_at"] = today
    return pantry, {"added": added, "bumped": bumped,
                    "unfilled": staged.get("unfilled", [])}


# ---------------------------------------------------------------- cook

def packs_for(need, pack_size):
    """Nearest whole pack, half up.

    v1 does not model half a jar, so a recipe amount has to become a whole number of
    packs. Nearest is the only rounding that lets meat and tins deplete while spice
    jars persist: 282 g of a 400 g pack is 1, but 1 g of a 15 g jar is 0.
    """
    if pack_size <= 0:
        return 0
    return int(need / pack_size + 0.5)


def dish_needs(dish):
    """What one cooking session of this dish consumes, by (name, unit).

    Flagged ingredients are skipped: they are stocked by neither shop, so nothing was
    ever bought against them and there is nothing in the pantry to deduct.
    """
    needs = {}
    for component in dish["components"]:
        for ing in component["ingredients"]:
            if ing.get("flagged"):
                continue
            buy = ing.get("buy")
            if not buy:
                continue
            key = (ing["name"], buy["unit"])
            needs[key] = needs.get(key, 0) + buy["amount"]
    return needs


def cook_dish(pantry, dish, today, plan_date=None, existing_ids=()):
    """Deduct a dish from the pantry. Returns (pantry, event).

    Only items with no target are touched. An item with a target belongs to the
    reserved breakfast/dinner set and a lunch may never draw it down (spec rule 14) —
    the same rule the plan's diff follows.
    """
    pantry = json.loads(json.dumps(pantry))
    if any("remaining" in i for i in pantry["items"]):
        return cook_exact(pantry, dish, today, plan_date, existing_ids)
    deductions, shortfalls = [], []

    for (name, unit), need in sorted(dish_needs(dish).items()):
        candidates = [i for i in pantry["items"]
                      if (i.get("cel") is None or "staples" in pantry)
                      and pantry_model.key_for(pantry, i.get("bought_against")) == pantry_model.key_for(pantry, name)
                      and i["pack_unit"] == unit
                      and i["qty"] > 0]
        if not candidates:
            reserved = any(i.get("cel") is not None and i.get("bought_against") == name
                           for i in pantry["items"])
            shortfalls.append({
                "ingredient": name, "amount": round(need, 2), "unit": unit,
                "reason": ("only the reserved breakfast/dinner set holds this, and a lunch "
                           "may not draw it down" if reserved else
                           "nothing in the pantry is recorded against this ingredient"),
            })
            continue

        want = packs_for(need, candidates[0]["pack_size"])
        if want == 0:
            continue                     # less than half a pack: nothing is used up

        left = want
        for row in candidates:
            if left <= 0:
                break
            take = min(left, row["qty"])
            if take <= 0:
                continue
            row["qty"] -= take
            left -= take
            deductions.append({
                "pantry_item_id": row["id"], "product": row["name"],
                "for_ingredient": name, "packs": take,
            })
        if left > 0:
            shortfalls.append({
                "ingredient": name, "amount": round(need, 2), "unit": unit,
                "reason": f"needed {want} pack(s), only {want - left} were on hand",
            })

    base = f"{today}-{dish['id']}"
    event = {
        "id": unique_id(base, set(existing_ids)),
        "dish_id": dish["id"],
        "dish_name": dish["name"],
        "date": today,
        "portions": int(dish["portions"]),
        "plan_date": plan_date,
        "deductions": deductions,
        "shortfalls": shortfalls,
        "pantry_updated_at_before": pantry.get("updated_at"),
    }
    pantry["updated_at"] = today
    return pantry, event


def cook_exact(pantry, dish, today, plan_date, existing_ids):
    import math
    needs = {}
    for (name, unit), amount in dish_needs(dish).items():
        key = (pantry_model.key_for(pantry, name), unit)
        needs[key] = needs.get(key, 0) + amount
    available = pantry_model.stock(pantry)
    shortages = [f"{name}: {amount:g} {unit}, jest {available.get((name,unit),0):g}" for (name,unit),amount in needs.items() if available.get((name,unit),0)+1e-8 < amount]
    if shortages:
        raise CookError('Nie odjęto zapasów. Wyjaśnij braki: ' + '; '.join(shortages))
    deductions = []
    for (name, unit), amount in needs.items():
        left = amount
        for row in pantry['items']:
            if pantry_model.key_for(pantry, row.get('bought_against')) != name or row['pack_unit'] != unit: continue
            take = min(left, pantry_model.remaining(row))
            if not take: continue
            before = json.loads(json.dumps(row))
            row['remaining'] = round(pantry_model.remaining(row)-take,6)
            row['qty'] = math.ceil(row['remaining']/row['pack_size'])
            deductions.append({'pantry_item_id':row['id'],'product':row['name'],'for_ingredient':name,'packs':before['qty']-row['qty'],'amount':take,'unit':unit,'before':before,'after':json.loads(json.dumps(row))})
            left -= take
            if left <= 1e-8: break
    event = {'id':unique_id(f"{today}-{dish['id']}",set(existing_ids)), 'dish_id':dish['id'], 'dish_name':dish['name'], 'date':today, 'portions':int(dish['portions']), 'plan_date':plan_date, 'deductions':deductions, 'shortfalls':[], 'pantry_updated_at_before':pantry.get('updated_at')}
    pantry['updated_at'] = today
    return pantry,event


def undo_cook(pantry, event):
    """Replay the event's deductions in reverse. Never recomputes them.

    Restoring `pantry_updated_at_before` too is what makes the round trip exact: after
    cook then undo, `pantry.json` is byte-identical to before the cook.
    """
    pantry = json.loads(json.dumps(pantry))
    by_id = {i["id"]: i for i in pantry["items"]}

    missing = [d["pantry_item_id"] for d in event["deductions"]
               if d["pantry_item_id"] not in by_id]
    if missing:
        raise CookError(
            f"cannot undo {event['id']!r}: pantry item(s) {missing} no longer exist, so the "
            f"refund would be incomplete. Nothing was changed.")

    for d in event["deductions"]:
        row = by_id[d['pantry_item_id']]
        if 'before' in d:
            if row != d['after']: raise CookError('Późniejsza zmiana zapasów uniemożliwia cofnięcie. Skoryguj stan.')
            row.clear(); row.update(d['before'])
        else:
            if 'remaining' in row:
                row['remaining'] += d['packs'] * row['pack_size']
            row['qty'] += d['packs']

    pantry["updated_at"] = event.get("pantry_updated_at_before")
    return pantry


# ---------------------------------------------------------------- cli

def load_cooked():
    path = DATA / "cooked.json"
    if not path.exists():
        return {"updated_at": None, "events": []}
    return read_json(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("record")
    c = sub.add_parser("cook"); c.add_argument("dish_id"); c.add_argument("--date")
    u = sub.add_parser("undo"); u.add_argument("event_id")
    sub.add_parser("history")
    args = ap.parse_args()

    today = getattr(args, "date", None) or date_cls.today().isoformat()

    if args.cmd == "record":
        pending = DATA / "cart_pending.json"
        if not pending.exists():
            print("Nie ma nic do zapisania (brak data/cart_pending.json).", file=sys.stderr)
            return 1
        try:
            pantry, report = record_cart(read_json(DATA / "pantry.json"),
                                         read_json(pending), today)
        except (RecordError, json.JSONDecodeError) as e:
            print(f"Nie zapisano: {e}", file=sys.stderr)
            print("Ani pantry.json, ani cart_pending.json nie zostały zmienione.",
                  file=sys.stderr)
            return 1
        write_json(DATA / "pantry.json", pantry)
        pending.unlink()                 # only after the commit succeeded
        print(f"Dodano {len(report['added'])} nowych pozycji, "
              f"uzupełniono {len(report['bumped'])}.")
        for row in report["added"]:
            print(f"  + {row['name'][:58]:60} {row['qty']}× {row['pack_size']:g} "
                  f"{row['pack_unit']}  (na: {row['bought_against']})")
        for pid, added, now in report["bumped"]:
            print(f"  ↑ {pid[:58]:60} +{added} → {now}")
        if report["unfilled"]:
            print(f"\nNie kupione ({len(report['unfilled'])}):")
            for u_ in report["unfilled"]:
                print(f"  - {u_['name']}: {u_['reason'][:90]}")
        print("\nUsunięto data/cart_pending.json.")
        return 0

    if args.cmd == "cook":
        menu = read_json(DATA / "menu.json")
        dish = next((d for d in menu["dishes"] if d["id"] == args.dish_id), None)
        if dish is None:
            print(f"Nie ma dania o id {args.dish_id!r}.", file=sys.stderr)
            return 1
        cooked = load_cooked()
        plan_date = None
        if (DATA / "plan.json").exists():
            plan_date = read_json(DATA / "plan.json").get("date")
        pantry, event = cook_dish(read_json(DATA / "pantry.json"), dish, today,
                                  plan_date, {e["id"] for e in cooked["events"]})
        write_json(DATA / "pantry.json", pantry)
        cooked["events"].append(event)
        cooked["updated_at"] = today
        write_json(DATA / "cooked.json", cooked)
        print(f"Ugotowano: {dish['name']} ({event['id']})")
        for d in event["deductions"]:
            print(f"  − {d['packs']}× {d['product'][:56]:58} (na: {d['for_ingredient']})")
        if not event["deductions"]:
            print("  (nic nie odjęto — nic w spiżarni nie jest przypisane do tych składników)")
        if event["shortfalls"]:
            print(f"\n  Brakowało ({len(event['shortfalls'])}):")
            for s in event["shortfalls"]:
                print(f"    {s['ingredient']} {s['amount']:g} {s['unit']} — {s['reason']}")
        return 0

    if args.cmd == "undo":
        cooked = load_cooked()
        event = next((e for e in cooked["events"] if e["id"] == args.event_id), None)
        if event is None:
            print(f"Nie ma wpisu {args.event_id!r}.", file=sys.stderr)
            return 1
        try:
            pantry = undo_cook(read_json(DATA / "pantry.json"), event)
        except CookError as e:
            print(f"Nie cofnięto: {e}", file=sys.stderr)
            return 1
        write_json(DATA / "pantry.json", pantry)
        cooked["events"] = [e for e in cooked["events"] if e["id"] != args.event_id]
        cooked["updated_at"] = today
        write_json(DATA / "cooked.json", cooked)
        print(f"Cofnięto {args.event_id}: oddano "
              f"{sum(d['packs'] for d in event['deductions'])} opakowań.")
        return 0

    if args.cmd == "history":
        cooked = load_cooked()
        if not cooked["events"]:
            print("Nic jeszcze nie ugotowano.")
            return 0
        for e in sorted(cooked["events"], key=lambda x: x["date"], reverse=True):
            n = sum(d["packs"] for d in e["deductions"])
            print(f"{e['date']}  {e['dish_name'][:44]:46} {e['portions']} porcje, "
                  f"−{n} opak.  [{e['id']}]")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
