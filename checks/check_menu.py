#!/usr/bin/env python3
"""Check data/menu.json against VERIFIER.md's M1 criteria.

Derived from the acceptance criteria, not from the writer that produced the file, so
that a bug in the writer shows up here instead of being asserted as correct behaviour.
The same check is what M2 holds a skill-added dish to, so nothing here may assume there
are exactly three dishes or that any particular dish exists.

Criteria covered (VERIFIER.md, M1):
  2  every dish carries the required fields
  3  every ingredient line carries the required fields
  5  an ingredient in neither shop is flagged and unpriced, and does not break the dish
  6  each dish declares its own portions, an integer >= 1
  --  stored per-portion totals reconcile with sum(lines) / portions

Reject conditions asserted here (VERIFIER.md, M1 "Reject if"):
  - a price appears for an ingredient that was never found
  - the dish's stored totals do not reconcile with its ingredient lines
"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MENU = REPO / "data" / "menu.json"

DISH_FIELDS = ["id", "name", "cuisine", "portions", "source", "photo",
               "time", "rating", "components", "steps", "per_portion", "flags"]
ING_FIELDS = ["name", "amount", "unit", "shop", "price_pln", "kcal", "protein_g"]
TIME_FIELDS = ["prep_min", "cook_min", "passive_min"]
SHOPS = {"frisco", "kuchnie_swiata"}

# A line may legitimately carry no price or nutrition only for one of these reasons.
EXCUSED = ("flagged", "to_taste", "optional")

errors = []


def err(where, msg):
    errors.append(f"{where}: {msg}")


def check_ingredient(w, ing):
    for f in ING_FIELDS:
        if f not in ing:
            err(w, f"missing field {f!r}")
    if errors and f"{w}: missing field 'name'" in errors:
        return

    if not isinstance(ing.get("name"), str) or not ing["name"].strip():
        err(w, "name must be a non-empty string")
    if not isinstance(ing.get("amount"), (int, float)) or ing["amount"] <= 0:
        err(w, f"amount must be a positive number, got {ing.get('amount')!r}")
    if not isinstance(ing.get("unit"), str) or not ing["unit"].strip():
        err(w, "unit must be a non-empty string")

    excused = any(ing.get(k) for k in EXCUSED)
    flagged = bool(ing.get("flagged"))

    # criterion 5 + reject condition: not stocked => no shop, and unpriced, never zero-priced
    if flagged:
        if ing.get("shop") is not None:
            err(w, f"flagged but tagged to shop {ing['shop']!r}")
        for f in ("price_pln", "kcal", "protein_g"):
            if ing.get(f) is not None:
                err(w, f"flagged but {f} is {ing[f]!r} — a flagged line must be unpriced, "
                       f"and 0 is a claim rather than an absence")
    else:
        if ing.get("shop") not in SHOPS:
            err(w, f"shop must be one of {sorted(SHOPS)}, got {ing.get('shop')!r}")
        if not isinstance(ing.get("price_pln"), (int, float)):
            err(w, f"price_pln must be a number, got {ing.get('price_pln')!r}")

    if not excused:
        for f in ("kcal", "protein_g"):
            if not isinstance(ing.get(f), (int, float)):
                err(w, f"{f} must be a number on a line that is not "
                       f"flagged/to_taste/optional, got {ing.get(f)!r}")
    elif not flagged:
        # to_taste / optional: the line IS stocked and IS bought, so it keeps its real
        # shop and price — the shopping list has to ask for it. But its nutrition must
        # be null, because a figure there would belong in totals it is excluded from.
        for f in ("kcal", "protein_g"):
            if ing.get(f) is not None:
                err(w, f"{f} is {ing[f]!r} on a to_taste/optional line, which is excluded "
                       f"from the totals — the figure is either unused or a lie")

    # buy quantities must be in units a cart can act on (SPEC: ml / g / pieces)
    buy = ing.get("buy")
    if buy is not None:
        if not isinstance(buy, dict) or "amount" not in buy or "unit" not in buy:
            err(w, "buy must be {amount, unit}")
        elif buy["unit"] not in ("g", "ml", "szt"):
            err(w, f"buy.unit must be g/ml/szt, got {buy['unit']!r}")


def check_dish(d, i):
    w = f"dish[{i}] {d.get('id', '?')}"
    for f in DISH_FIELDS:
        if f not in d:
            err(w, f"missing field {f!r}")

    # criterion 6
    p = d.get("portions")
    if not isinstance(p, int) or isinstance(p, bool) or p < 1:
        err(w, f"portions must be an integer >= 1, got {p!r}")

    for f in ("id", "name", "cuisine", "source"):
        if not isinstance(d.get(f), str) or not d.get(f, "").strip():
            err(w, f"{f} must be a non-empty string")

    # criterion 2: a photo path, not merely the key
    if not isinstance(d.get("photo"), str) or not d.get("photo", "").strip():
        err(w, f"photo must be a path, got {d.get('photo')!r}")
    elif not (REPO / d["photo"]).exists():
        err(w, f"photo {d['photo']!r} does not exist on disk")

    t = d.get("time")
    if not isinstance(t, dict):
        err(w, "time must be an object")
    else:
        for f in TIME_FIELDS:
            if not isinstance(t.get(f), int) or t.get(f, -1) < 0:
                err(w, f"time.{f} must be a non-negative integer, got {t.get(f)!r}")

    if d.get("rating") is not None and d["rating"] not in (1, 2, 3, 4, 5):
        err(w, f"rating must be null or 1-5, got {d['rating']!r}")

    if not isinstance(d.get("steps"), list) or not d.get("steps"):
        err(w, "steps must be a non-empty list")

    comps = d.get("components")
    if not isinstance(comps, list) or not comps:
        err(w, "components must be a non-empty list")
        return

    lines = []
    for ci, c in enumerate(comps):
        if not isinstance(c, dict) or not isinstance(c.get("name"), str):
            err(w, f"component[{ci}] must have a name")
            continue
        ings = c.get("ingredients")
        if not isinstance(ings, list) or not ings:
            err(w, f"component {c['name']!r} has no ingredients")
            continue
        for ii, ing in enumerate(ings):
            check_ingredient(f"{w} / {c['name']} / ing[{ii}]", ing)
            lines.append(ing)

    # criterion 5: a flagged ingredient must not break the dish
    if any(i.get("flagged") for i in lines) and "ingredient_not_found" not in (d.get("flags") or []):
        err(w, "has a flagged ingredient but no 'ingredient_not_found' in flags")

    # totals reconcile with the lines
    stored = d.get("per_portion")
    if not isinstance(stored, dict):
        err(w, "per_portion must be an object")
        return
    if not isinstance(p, int) or p < 1:
        return

    sums = {"kcal": 0.0, "protein_g": 0.0, "price_pln": 0.0}
    keymap = {"kcal": "kcal", "protein_g": "protein_g", "price_pln": "price_pln"}
    for ing in lines:
        if any(ing.get(k) for k in EXCUSED):
            continue
        for out, src in keymap.items():
            v = ing.get(src)
            if isinstance(v, (int, float)):
                sums[out] += v

    for f, tol in (("kcal", 1.0), ("protein_g", 0.15), ("price_pln", 0.05)):
        if f not in stored:
            err(w, f"per_portion.{f} missing")
            continue
        want = sums[f] / p
        got = stored[f]
        if not isinstance(got, (int, float)):
            err(w, f"per_portion.{f} must be a number, got {got!r}")
        elif abs(got - want) > tol:
            err(w, f"per_portion.{f} is {got} but sum(lines)/portions = {want:.2f} "
                   f"(tolerance {tol})")


def main():
    if not MENU.exists():
        print(f"FAIL: {MENU} does not exist", file=sys.stderr)
        return 1
    try:
        menu = json.loads(MENU.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"FAIL: {MENU} is not valid JSON: {e}", file=sys.stderr)
        return 1

    if "dishes" not in menu or not isinstance(menu["dishes"], list):
        print("FAIL: menu.json has no 'dishes' list", file=sys.stderr)
        return 1
    if not menu["dishes"]:
        print("FAIL: menu.json has no dishes", file=sys.stderr)
        return 1

    # no global portions value may exist (VERIFIER M1 criterion 6)
    if "recipe_portions" in menu:
        err("menu", "a global 'recipe_portions' exists; portions are per dish")

    ids = [d.get("id") for d in menu["dishes"]]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        err("menu", f"duplicate dish ids: {sorted(dupes)}")

    for i, d in enumerate(menu["dishes"]):
        check_dish(d, i)

    if errors:
        print(f"FAIL: {len(errors)} problem(s) in {MENU.relative_to(REPO)}", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    print(f"OK: {len(menu['dishes'])} dish(es) in data/menu.json pass M1's criteria.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
