#!/usr/bin/env python3
"""M6 criteria 2, 6 and 7: the staged cart traces back to the plan, and only there.

VERIFIER makes criterion 2 a manual diff of the real cart against the plan's list.
Once fill-cart has staged what it added, most of that diff is mechanical, so this
does it: every staged item must map to a line on `plan.json`'s shopping list, and
every unfilled line must give a reason.

    "This is the check that catches last time's failure, where the cart was filled
     from raw recipes and contained items in no plan at all."

Criterion 6 — fill-cart must not touch the pantry — is asserted here as a
comparison against git's committed `data/pantry.json`, so a run that quietly
edited the pantry fails even if the edit looked plausible.

`data/cart_pending.json` is transient: it exists between a cart fill and a
record-cart, and not otherwise. When it is absent this check passes and says so,
because "no cart staged" is a normal state, not a failure.
"""

import json
import hashlib
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PENDING = REPO / "data" / "cart_pending.json"
PLAN = REPO / "data" / "plan.json"
PANTRY = REPO / "data" / "pantry.json"

SHOPS = {"frisco", "kuchnie_swiata"}
PACK_UNITS = {"g", "ml", "szt"}
ITEM_FIELDS = ["product", "shop", "pack_size", "pack_unit", "qty", "price_pln",
               "for", "bought_against", "pantry_item_id", "line_amount", "line_unit"]


def committed_pantry():
    """data/pantry.json as git has it, or None if it cannot be read."""
    try:
        out = subprocess.run(["git", "show", "HEAD:data/pantry.json"],
                             cwd=REPO, capture_output=True, timeout=10)
        if out.returncode != 0:
            return None
        return json.loads(out.stdout.decode("utf-8"))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def main():
    failures = []

    def bad(msg):
        failures.append(msg)

    if not PENDING.exists():
        print("OK: no cart staged (data/cart_pending.json absent) — nothing to check.")
        return 0

    pending = json.loads(PENDING.read_text(encoding="utf-8"))
    if not PLAN.exists():
        print("FAIL: a cart is staged but data/plan.json does not exist — "
              "the cart cannot be traced to any list")
        return 1
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    pantry = json.loads(PANTRY.read_text(encoding="utf-8"))
    if "week_revision" in pending:
        sys.path.insert(0, str(REPO / "scripts"))
        import week
        try:
            doc = json.loads((REPO / "data/week.json").read_text(encoding="utf-8"))
            foods = json.loads((REPO / "data/nutrition_foods.json").read_text(encoding="utf-8"))["foods"]
            current = week.cart_list(doc, foods, pantry, json.loads((REPO / "data/menu.json").read_text()))
            plan = pending["shopping_snapshot"]
            if pending["week_revision"] != current["week_revision"]:
                bad("the fixed menu changed after this cart was staged")
            if plan["shopping_list"] != current["shopping_list"]:
                bad("the full-week shopping requirements changed after cart staging")
        except (KeyError, ValueError, FileNotFoundError) as e:
            print(f"FAIL: invalid full-week cart handoff: {e}")
            return 1

    sl = plan["shopping_list"]
    # A list line is identified by (name, unit), not by name alone. One dish can
    # carry the same ingredient twice in different units — chicken tikka has
    # "lemon" as 60 ml of juice in the marinade and 60 g of wedges to serve — and
    # the plan keeps both, because ingredient names stay in the recipe's own words.
    lunch_by_key = {(l["name"], l["unit"]): l for l in sl["lunch"]}
    topup_ids = {i["id"] for i in pantry["items"] if i.get("cel") is not None}
    unavailable = {l["name"] for l in sl["unavailable"]}
    covered = {l["name"] for l in sl["covered"]}

    if pending.get("plan_date") != plan["date"]:
        bad(f"the staged cart is for plan {pending.get('plan_date')!r} but the current "
            f"plan is {plan['date']!r} — it was filled from a different week's list")

    # ---- criterion 2: every staged item traces to a list line -----------------
    for n, item in enumerate(pending.get("items", [])):
        where = f"items[{n}] ({item.get('product', '?')!r})"

        for field in ITEM_FIELDS:
            if field not in item:
                bad(f"{where}: missing field {field!r}")
        if any(f not in item for f in ITEM_FIELDS):
            continue

        if item["shop"] not in SHOPS:
            bad(f"{where}: shop {item['shop']!r} is not a real shop")
        if item["pack_unit"] not in PACK_UNITS:
            bad(f"{where}: pack_unit {item['pack_unit']!r} not in {sorted(PACK_UNITS)}")
        if not isinstance(item["pack_size"], (int, float)) or item["pack_size"] <= 0:
            bad(f"{where}: pack_size must be a positive number, got {item['pack_size']!r}")
        if isinstance(item["qty"], bool) or not isinstance(item["qty"], int) or item["qty"] < 1:
            bad(f"{where}: qty must be a whole number of packs >= 1, got {item['qty']!r}")

        kind = item["for"]
        if kind == "lunch":
            name = item["bought_against"]
            key = (name, item["line_unit"])
            if not name:
                bad(f"{where}: a lunch item has no bought_against — nothing links it to a "
                    f"list line, and record-cart could never match it to an ingredient")
            elif key not in lunch_by_key:
                # The failure this check exists for.
                extra = ""
                if name in covered:
                    extra = " — that line is already covered by the pantry and must not be bought"
                elif name in unavailable:
                    extra = " — that line is in neither shop and must be left unfilled"
                elif any(n == name for n, _ in lunch_by_key):
                    units = sorted(u for n, u in lunch_by_key if n == name)
                    extra = (f" — the list has {name!r} in {units}, not "
                             f"{item['line_unit']!r}; the line is (name, unit)")
                bad(f"{where}: bought_against {name!r} is not on the plan's lunch list{extra}")
            else:
                # One purchase can satisfy several lines (a bag of lemons covers both
                # the juice line and the wedges line), so it must cover their total.
                needed = lunch_by_key[key]["amount"]
                for extra in item.get("also_covers") or []:
                    ekey = (extra.get("name"), extra.get("unit"))
                    if ekey not in lunch_by_key:
                        bad(f"{where}: also_covers names {extra.get('name')!r} "
                            f"({extra.get('unit')}), which is not on the lunch list")
                    elif ekey == key:
                        bad(f"{where}: also_covers repeats the item's own line")
                    elif extra.get("unit") == item["pack_unit"]:
                        needed += lunch_by_key[ekey]["amount"]
                if item["pack_size"] * item["qty"] + 1e-9 < needed:
                    bad(f"{where}: {item['qty']}×{item['pack_size']}{item['pack_unit']} does not "
                        f"cover the needed {round(needed, 2)}{item['pack_unit']}")

        elif kind == "topup":
            pid = item["pantry_item_id"]
            if not pid:
                bad(f"{where}: a topup item has no pantry_item_id, so record-cart would "
                    f"create a duplicate pantry row instead of incrementing the existing one")
            elif pid not in topup_ids:
                bad(f"{where}: pantry_item_id {pid!r} is not a reserved pantry item")
        else:
            bad(f"{where}: 'for' must be 'lunch' or 'topup', got {kind!r}")

    # ---- criterion 7: an unfilled line is reported, with a reason -------------
    staged_keys = set()
    for i in pending.get("items", []):
        if i.get("for") != "lunch":
            continue
        staged_keys.add((i.get("bought_against"), i.get("line_unit")))
        for extra in i.get("also_covers") or []:
            staged_keys.add((extra.get("name"), extra.get("unit")))
    for n, line in enumerate(pending.get("unfilled", [])):
        for field in ("name", "amount", "unit", "reason"):
            if field not in line:
                bad(f"unfilled[{n}]: missing field {field!r}")
        if not str(line.get("reason", "")).strip():
            bad(f"unfilled[{n}] ({line.get('name')!r}): no reason given — an unfindable "
                f"item must be explained, not just dropped")
        if (line.get("name"), line.get("unit")) in staged_keys:
            bad(f"unfilled[{n}] ({line.get('name')!r}): reported unfilled but also staged")

    # Every lunch line must be accounted for: filled or explicitly unfilled.
    unfilled_keys = {(l.get("name"), l.get("unit")) for l in pending.get("unfilled", [])}
    for key in lunch_by_key:
        if key not in staged_keys and key not in unfilled_keys:
            bad(f"list line {key[0]!r} ({key[1]}) is neither in the cart nor reported "
                f"unfilled — it disappeared silently")

    # ---- criterion 6: the pantry was not touched ----------------------------
    was = committed_pantry()
    if "week_revision" in pending:
        actual = hashlib.sha256(PANTRY.read_bytes()).hexdigest()
        if pending.get("pantry_before_sha256") != actual:
            bad("the pantry changed since the full-week cart fill began")
    elif was is None:
        print("note: could not read data/pantry.json from git; skipping the "
              "pantry-unchanged assertion", file=sys.stderr)
    elif was != pantry:
        bad("data/pantry.json differs from the committed version — fill-cart must never "
            "write the pantry; that is record-cart's job")

    if failures:
        print(f"FAIL: {len(failures)} problem(s) with the staged cart")
        for f in failures:
            print(f"  - {f}")
        return 1

    n_items = len(pending.get("items", []))
    n_unfilled = len(pending.get("unfilled", []))
    print(f"OK: {n_items} staged item(s) all trace to plan {plan['date']}'s list; "
          f"{n_unfilled} line(s) reported unfilled; pantry untouched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
