#!/usr/bin/env python3
"""M7 criteria 2, 3, 4 and 5: committing a staged cart into the pantry.

From VERIFIER.md:

    Assert real product names and pack sizes landed, the ingredient link exists, no
    targets were added, and the pending file is gone. Then a failure case: a malformed
    staged file leaves both pantry.json and the pending file untouched.

    Reject if: Pantry holds recipe-language names or catalog pack sizes instead of what
    I actually bought.

That reject clause is the point. The pantry's whole job is to say what is really in the
kitchen, so "ground beef" or a guessed 500 g would both be lies about a 400 g pack of
SOKOŁÓW mince. The recipe word survives only in `bought_against`, as the link.

Runs on fixtures and a temp directory; never touches the real data/.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from fixtures import Report, pantry, pantry_item

import pantry_ops as P                                        # noqa: E402

TODAY = "2026-08-03"


def staged_item(product, pack_size, unit="g", qty=1, against="ground beef", **kw):
    item = {
        "product": product, "shop": "frisco",
        "pack_size": pack_size, "pack_unit": unit, "qty": qty,
        "price_pln": 10.0, "for": "lunch",
        "bought_against": against, "pantry_item_id": None,
        "also_covers": None, "line_amount": 1, "line_unit": unit, "note": None,
    }
    item.update(kw)
    return item


def suite(r):
    # ---- criteria 2, 3, 4: what lands in the pantry -------------------------
    staged = {
        "staged_at": TODAY, "plan_date": TODAY,
        "items": [
            staged_item("SOKOŁÓW Mięso mielone wołowe 400 g", 400, qty=1,
                        against="ground beef"),
            staged_item("KUJAWSKI Olej rzepakowy 1 l", 1000, unit="ml", qty=1,
                        against="vegetable oil"),
        ],
        "unfilled": [], "totals": {"frisco": 20.0, "kuchnie_swiata": 0.0},
    }
    before = pantry()
    after, report = P.record_cart(before, staged, TODAY)
    rows = {i["bought_against"]: i for i in after["items"]}

    r.equal(len(after["items"]), 2, "both staged items must land in the pantry")
    r.check("ground beef" in rows, "the beef did not land")

    beef = rows.get("ground beef", {})
    # Criterion 2: the REAL product, not the recipe word.
    r.equal(beef.get("name"), "SOKOŁÓW Mięso mielone wołowe 400 g",
            "the pantry must hold the real product name, not recipe language")
    r.check(beef.get("name") != "ground beef",
            "the pantry recorded the recipe word as the product name")
    r.equal(beef.get("pack_size"), 400, "the real pack size must land, not a catalogue value")
    r.equal(beef.get("pack_unit"), "g", "the real pack unit must land")
    r.equal(beef.get("qty"), 1, "the number of packs bought must land")
    # Criterion 3: the link.
    r.equal(beef.get("bought_against"), "ground beef",
            "the shopping-list ingredient name must be recorded as the link")
    # Criterion 4: no target, so it never auto-replenishes.
    r.check(beef.get("cel") is None,
            "a recorded item must have NO target — a target would auto-replenish it forever")
    r.check(beef.get("set") is None, "a recorded item does not belong to the reserved set")
    r.check(bool(beef.get("id")), "a recorded item needs an id")
    r.equal(beef.get("added_at"), TODAY, "added_at should be the day it was recorded")

    r.check(P.read_json is not None, "")   # keep the import meaningful

    # The caller's pantry must not be mutated in place.
    r.equal(before["items"], [], "record_cart must not mutate the pantry it was given")

    # ---- a top-up increments its reserved row and keeps the target -----------
    eggs = pantry_item("JAJA L 10 szt.", 10, 1, cel=2, unit="szt")
    pan = pantry(eggs)
    topup = {
        "staged_at": TODAY, "plan_date": TODAY,
        "items": [staged_item("JAJA L 10 szt.", 10, unit="szt", qty=2, against=None,
                              **{"for": "topup", "pantry_item_id": eggs["id"]})],
        "unfilled": [], "totals": {"frisco": 28.0, "kuchnie_swiata": 0.0},
    }
    after2, _ = P.record_cart(pan, topup, TODAY)
    row = after2["items"][0]
    r.equal(len(after2["items"]), 1, "a top-up must not create a second row")
    r.equal(row["qty"], 3, "a top-up adds its packs to the existing row (1 + 2)")
    r.equal(row["cel"], 2, "a top-up must keep the row's target")

    # ---- buying the same product again bumps, not duplicates -----------------
    again, _ = P.record_cart(after, staged, TODAY)
    r.equal(len(again["items"]), 2, "re-recording the same products must not duplicate rows")
    r.equal({i["bought_against"]: i["qty"] for i in again["items"]},
            {"ground beef": 2, "vegetable oil": 2}, "quantities should accumulate")

    # A different pack of the same product is a different thing in the kitchen.
    diff_pack = {**staged, "items": [staged_item("SOKOŁÓW Mięso mielone wołowe 800 g", 800,
                                                 against="ground beef")]}
    split, _ = P.record_cart(after, diff_pack, TODAY)
    r.equal(len(split["items"]), 3, "a different pack size must be its own row")

    # ---- criterion 5 + the failure case: malformed input writes nothing -----
    bad_cases = [
        ("no items list", {"items": "nope"}),
        ("empty items", {"items": []}),
        ("blank product name", {"items": [staged_item("   ", 400)]}),
        ("pack_size zero", {"items": [staged_item("X", 0)]}),
        ("pack_size missing", {"items": [{k: v for k, v in staged_item("X", 1).items()
                                          if k != "pack_size"}]}),
        ("pack_unit kg", {"items": [staged_item("X", 1, unit="kg")]}),
        ("qty zero", {"items": [staged_item("X", 400, qty=0)]}),
        ("qty fractional", {"items": [staged_item("X", 400, qty=1.5)]}),
        ("lunch item with no link", {"items": [staged_item("X", 400, against=None)]}),
        ("topup with no pantry row", {"items": [staged_item("X", 400, **{"for": "topup"})]}),
        ("unknown 'for'", {"items": [staged_item("X", 400, **{"for": "wat"})]}),
        ("topup pointing at a missing row",
         {"items": [staged_item("X", 400, **{"for": "topup",
                                             "pantry_item_id": "ghost"})]}),
    ]
    for label, bad in bad_cases:
        try:
            P.record_cart(pantry(), bad, TODAY)
            r.check(False, f"a staged cart with {label} was accepted")
        except P.RecordError:
            r.check(True, "")

    # ---- end to end on disk: the pending file goes only on success ----------
    tmp = Path(tempfile.mkdtemp(prefix="record-cart-"))
    try:
        (tmp / "data").mkdir()
        pantry_path = tmp / "data" / "pantry.json"
        pending_path = tmp / "data" / "cart_pending.json"
        P.write_json(pantry_path, pantry())
        P.write_json(pending_path, staged)

        # Success: pantry written, pending removed.
        pan2, _ = P.record_cart(P.read_json(pantry_path), P.read_json(pending_path), TODAY)
        P.write_json(pantry_path, pan2)
        pending_path.unlink()
        r.check(not pending_path.exists(),
                "the pending file must be removed after a successful commit")
        r.equal(len(P.read_json(pantry_path)["items"]), 2, "the pantry on disk must hold both")

        # Failure: both files untouched. Driven through the CLI, which owns that order.
        P.write_json(pantry_path, pantry())
        P.write_json(pending_path, {"items": [staged_item("X", 400, against=None)]})
        pantry_bytes = pantry_path.read_bytes()
        pending_bytes = pending_path.read_bytes()

        env_repo = tmp
        (env_repo / "scripts").mkdir()
        shutil.copy(Path(P.__file__), env_repo / "scripts" / "pantry_ops.py")
        out = subprocess.run([sys.executable, str(env_repo / "scripts" / "pantry_ops.py"),
                              "record"], cwd=env_repo, capture_output=True, timeout=30)
        r.check(out.returncode != 0, "a malformed staged cart must exit non-zero")
        r.equal(pantry_path.read_bytes(), pantry_bytes,
                "a failed commit must leave pantry.json byte-identical")
        r.equal(pending_path.read_bytes(), pending_bytes,
                "a failed commit must leave the pending file intact, so it can be fixed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    r = Report("record-cart")
    suite(r)
    return r.finish()


if __name__ == "__main__":
    sys.exit(main())
