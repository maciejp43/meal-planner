#!/usr/bin/env python3
"""M4 criteria 1 and 2: the pantry's two halves are distinguishable and well formed.

Derived from VERIFIER.md's M4 criteria, not from scripts/serve.py:

    1. data/pantry.json holds the breakfast/dinner set, each item with a target (cel).
    2. Items recorded from carts have no target.
    ... required fields present; quantities are whole units (no partials, per spec).

The load-bearing claim is that `cel` cleanly splits the file. Items with a target are
the reserved set the weekly list tops up and a lunch dish may never draw down; items
without one came from a cart and are only rebought when a plan needs them. If that
split blurs — a cart item with a target, or a set item without one — the weekly
shopping maths silently shops for the wrong things.
"""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PANTRY = REPO / "data" / "pantry.json"

FIELDS = ["id", "name", "shop", "pack_size", "pack_unit",
          "qty", "cel", "set", "bought_against", "added_at"]
PACK_UNITS = {"g", "ml", "szt"}
SHOPS = {"frisco", "kuchnie_swiata", None}
SETS = {"sniadania", None}


def main():
    errors = []

    def bad(msg):
        errors.append(msg)

    data = json.loads(PANTRY.read_text(encoding="utf-8"))

    if not isinstance(data.get("items"), list):
        print("FAIL: pantry.json has no 'items' list")
        return 1
    if "updated_at" not in data:
        bad("top level is missing 'updated_at'")

    items = data["items"]
    seen_ids = set()
    n_set = n_cart = 0

    for n, item in enumerate(items):
        where = f"item[{n}] ({item.get('name', item.get('id', '?'))!r})"

        for field in FIELDS:
            if field not in item:
                bad(f"{where}: missing field {field!r}")
        if any(f not in item for f in FIELDS):
            continue

        if not item["id"] or item["id"] in seen_ids:
            bad(f"{where}: id {item['id']!r} is empty or duplicated")
        seen_ids.add(item["id"])

        if not str(item["name"]).strip():
            bad(f"{where}: name is empty")

        if item["shop"] not in SHOPS:
            bad(f"{where}: shop {item['shop']!r} not in {sorted(map(str, SHOPS))}")

        if item["pack_unit"] not in PACK_UNITS:
            bad(f"{where}: pack_unit {item['pack_unit']!r} not in {sorted(PACK_UNITS)}")

        if not isinstance(item["pack_size"], (int, float)) or item["pack_size"] <= 0:
            bad(f"{where}: pack_size must be a positive number, got {item['pack_size']!r}")

        # Whole units only — v1 does not model half a jar (spec rule 16).
        qty = item["qty"]
        if isinstance(qty, bool) or not isinstance(qty, int):
            bad(f"{where}: qty must be a whole number, got {qty!r} — no partial packs in v1")
        elif qty < 0:
            bad(f"{where}: qty is negative ({qty})")

        cel, in_set = item["cel"], item["set"]
        if in_set not in SETS:
            bad(f"{where}: set {in_set!r} not in {sorted(map(str, SETS))}")

        if cel is None:
            # Criterion 2: a cart-recorded item carries no target.
            n_cart += 1
            if in_set is not None:
                bad(f"{where}: no cel, so it is cart-recorded, but set is {in_set!r} "
                    f"— it would be treated as reserved")
        else:
            # Criterion 1: a breakfast/dinner item carries a target.
            n_set += 1
            if isinstance(cel, bool) or not isinstance(cel, int):
                bad(f"{where}: cel must be a whole number of packs, got {cel!r}")
            elif cel < 1:
                bad(f"{where}: cel is {cel} — a target below 1 pack means it is not "
                    f"really in the set")
            if in_set is None:
                bad(f"{where}: has cel {cel} but set is null — it would be topped up "
                    f"without belonging to the reserved set")

    if errors:
        print(f"FAIL: {len(errors)} problem(s) in data/pantry.json")
        for e in errors:
            print(f"  - {e}")
        return 1

    print(f"OK: pantry has {n_set} reserved item(s) with a target and "
          f"{n_cart} cart-recorded item(s) without one.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
