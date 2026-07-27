#!/usr/bin/env python3
"""The end-to-end happy path: seed → plan → list → swap → record → replan → cook → undo.

From VERIFIER.md:

    Its job is catching **wiring breakage**, which is where things actually break — not
    logic detail, which the per-milestone checks cover.

So this deliberately does not re-test rules. It runs the whole flow once and asserts the
handoffs: that the plan's list is what record-cart can consume, that what record-cart
writes is what the next plan's diff can see, and that what a cook deducts is what an undo
puts back. Each of those is a seam between two files written at different milestones, and
a seam is what breaks when a field gets renamed.

Runs on a throwaway data directory. The real `data/` is never touched, and this check
hashes it before and after to prove that.
"""

import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

from fixtures import Report, dish, ingredient, menu, pantry, pantry_item

import pantry_ops as PO                                       # noqa: E402
import plan as P                                              # noqa: E402

REPO = Path(__file__).resolve().parent.parent
REAL_DATA = REPO / "data"

WEEK1, WEEK2 = "2026-09-07", "2026-09-14"


class Seam(Exception):
    """A handoff between two files is broken — usually a renamed field."""


def fingerprint(directory):
    """Hash every file under a directory, so a stray write anywhere is visible."""
    h = hashlib.sha256()
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        h.update(str(path.relative_to(directory)).encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def seed_menu():
    """Four dishes, all inside the kcal band, with distinct ingredients.

    Distinct ingredients matter: step 4 asserts a swap changes the shopping list, which
    it cannot if every dish shops for the same things.
    """
    return menu(
        dish("wolowina", 2, 1000, protein=50, cuisine="polska", ingredients=[
            ingredient("ground beef", 400), ingredient("rice", 200),
            ingredient("salt", 5, to_taste=True),
        ]),
        dish("kurczak", 2, 900, protein=55, cuisine="indyjska", ingredients=[
            ingredient("chicken thighs", 500), ingredient("rice", 200),
        ]),
        dish("tofu", 2, 1050, protein=40, cuisine="chinska", ingredients=[
            ingredient("tofu", 300), ingredient("noodles", 250),
            ingredient("sichuan pepper", 2, flagged=True),
        ]),
        dish("losos", 1, 950, protein=45, cuisine="europejska", ingredients=[
            ingredient("salmon fillet", 150), ingredient("potatoes", 200),
        ]),
    )


def staged_cart(plan_date):
    """A cart as fill-cart would stage it: real products, real packs, the link."""
    return {
        "staged_at": plan_date, "plan_date": plan_date,
        "items": [
            {"product": "SOKOŁÓW Mięso mielone wołowe 400 g", "shop": "frisco",
             "pack_size": 400, "pack_unit": "g", "qty": 2, "price_pln": 37.98,
             "for": "lunch", "bought_against": "ground beef", "pantry_item_id": None,
             "also_covers": None, "line_amount": 400, "line_unit": "g", "note": None},
            {"product": "KUPIEC Ryż biały 1 kg", "shop": "frisco",
             "pack_size": 1000, "pack_unit": "g", "qty": 1, "price_pln": 8.19,
             "for": "lunch", "bought_against": "rice", "pantry_item_id": None,
             "also_covers": None, "line_amount": 400, "line_unit": "g", "note": None},
            {"product": "JAJA Wolny wybieg L 10 szt.", "shop": "frisco",
             "pack_size": 10, "pack_unit": "szt", "qty": 1, "price_pln": 13.99,
             "for": "topup", "bought_against": None, "pantry_item_id": "jaja-l",
             "also_covers": None, "line_amount": 1, "line_unit": "szt", "note": None},
        ],
        "unfilled": [], "totals": {"frisco": 60.16, "kuchnie_swiata": 0.0},
    }


def suite(r, tmp):
    data = tmp / "data"
    plans = data / "plans"
    data.mkdir()
    plans.mkdir()

    # ---- 1. seed -----------------------------------------------------------
    m = seed_menu()
    pan = pantry(
        {**pantry_item("JAJA Wolny wybieg L 10 szt.", 10, 1, cel=2, unit="szt"),
         "id": "jaja-l"},
    )
    PO.write_json(data / "menu.json", m)
    PO.write_json(data / "pantry.json", pan)
    r.check((data / "menu.json").exists(), "the seeded menu must be on disk")

    # ---- 2. plan -----------------------------------------------------------
    plan1 = P.build_plan(m, pan, P.load_history(plans_dir=plans), WEEK1)
    PO.write_json(plans / f"{WEEK1}.json", plan1)
    PO.write_json(data / "plan.json", plan1)

    r.equal(len(plan1["dishes"]), 3, "a plan holds exactly 3 dishes")
    r.equal(plan1["lunches"], sum(d["portions"] for d in plan1["dishes"]),
            "the stated lunch count must equal the sum of the picked dishes' portions")
    r.check(plan1["lunches"] in (5, 6), f"a week is 5 or 6 lunches, got {plan1['lunches']}")
    r.check(plan1["nutrition"]["kcal_ok"],
            f"the pick must be inside the kcal band, got {plan1['per_lunch']['kcal']}")

    # ---- 3. the list ------------------------------------------------------
    sl1 = plan1["shopping_list"]

    # Named sections first: a renamed key is the commonest seam break, and it must
    # produce a readable failure rather than a KeyError twenty lines later.
    missing = [s for s in ("lunch", "pantry_topup", "covered", "unavailable")
               if s not in sl1]
    if missing:
        raise Seam(f"shopping_list is missing section(s) {missing} — the plan's own "
                   f"consumers (fill-cart, the plan page, this check) all read them by "
                   f"name, so a rename breaks every one of them")

    r.check(sl1["lunch"], "the shopping list must not be empty")

    forbidden = {"pid", "product_id", "ks_id", "sku", "ean", "barcode", "id"}
    bad = []

    def scan(node, path="shopping_list"):
        if isinstance(node, dict):
            for k, v in node.items():
                if k.lower() in forbidden:
                    bad.append(f"{path}.{k}")
                scan(v, f"{path}.{k}")
        elif isinstance(node, list):
            for n, v in enumerate(node):
                scan(v, f"{path}[{n}]")
        elif isinstance(node, str) and node.isdigit():
            bad.append(f"{path}={node!r}")

    scan(sl1)
    r.check(not bad, f"no product ID may reach the shopping list: {bad}")

    picked = [next(d for d in m["dishes"] if d["id"] == pd["id"]) for pd in plan1["dishes"]]
    planned = {i["name"] for d in picked for c in d["components"] for i in c["ingredients"]}
    accounted = {l["name"] for s in ("lunch", "covered", "unavailable") for l in sl1[s]}
    r.equal(accounted, planned, "every planned ingredient must be on the list, covered, "
                                "or flagged unavailable")

    # ---- 4. swap ----------------------------------------------------------
    ids = [d["id"] for d in plan1["dishes"]]
    spare = next(d["id"] for d in m["dishes"] if d["id"] not in ids)
    swapped_ids = [spare] + ids[1:]
    plan2 = P.build_plan(m, pan, [], WEEK1, dish_ids=swapped_ids)
    PO.write_json(data / "plan.json", plan2)

    r.equal([d["id"] for d in plan2["dishes"]], swapped_ids, "the swap must be honoured")
    r.check(plan2["per_lunch"] != plan1["per_lunch"],
            "a swap must recompute nutrition, but per_lunch is unchanged")
    r.check({(l["name"], l["amount"]) for l in plan2["shopping_list"]["lunch"]}
            != {(l["name"], l["amount"]) for l in sl1["lunch"]},
            "a swap must recompute the shopping list, but it is unchanged")

    # Plan the week that the staged cart below was filled against.
    plan2 = P.build_plan(m, pan, [], WEEK1, dish_ids=["wolowina", "kurczak", "losos"])
    PO.write_json(data / "plan.json", plan2)
    before_record = {l["name"]: l["amount"] for l in plan2["shopping_list"]["lunch"]}
    r.check("ground beef" in before_record and "rice" in before_record,
            "the seeded week should need beef and rice, so recording them can reduce the list")

    # ---- 5. record a cart -------------------------------------------------
    pan_after, report = PO.record_cart(pan, staged_cart(WEEK1), WEEK1)
    PO.write_json(data / "pantry.json", pan_after)

    for field in ("bought_against", "name", "pack_size", "pack_unit", "qty", "cel"):
        absent = [i.get("id", "?") for i in pan_after["items"] if field not in i]
        if absent:
            raise Seam(f"recorded pantry row(s) {absent} have no {field!r} field. "
                       f"record-cart writes it and both the plan's diff and cook "
                       f"deduction read it — a rename here silently strands the stock")

    rows = {i["bought_against"]: i for i in pan_after["items"] if i["cel"] is None}
    r.equal(len(report["added"]), 2, "the two lunch products must be added")
    r.check("ground beef" in rows, "the beef must land linked to its ingredient")
    r.equal(rows.get("ground beef", {}).get("name"), "SOKOŁÓW Mięso mielone wołowe 400 g",
            "the pantry must hold the real product, not the recipe word")
    r.equal(rows.get("ground beef", {}).get("qty"), 2, "both packs must land")
    eggs = next(i for i in pan_after["items"] if i["id"] == "jaja-l")
    r.equal(eggs["qty"], 2, "the top-up must increment the reserved row (1 + 1)")
    r.equal(eggs["cel"], 2, "the top-up must keep the reserved row's target")

    # ---- 6. replan: the recorded stock must reduce the list ---------------
    plan3 = P.build_plan(m, pan_after, P.load_history(plans_dir=plans), WEEK2,
                         dish_ids=["wolowina", "kurczak", "losos"])
    PO.write_json(plans / f"{WEEK2}.json", plan3)
    PO.write_json(data / "plan.json", plan3)

    after_record = {l["name"]: l["amount"] for l in plan3["shopping_list"]["lunch"]}
    covered = {l["name"] for l in plan3["shopping_list"]["covered"]}

    r.check("ground beef" not in after_record,
            "800 g of recorded beef covers a 400 g need, so it must leave the buy list")
    r.check("ground beef" in covered,
            "the covered beef must be reported as covered, not silently dropped")
    r.check("rice" not in after_record,
            "1 kg of recorded rice covers a 400 g need")
    r.check(len(after_record) < len(before_record),
            f"the list must shrink after recording stock: "
            f"{len(before_record)} -> {len(after_record)}")

    # The reserved eggs must still not be raided by any of this.
    r.equal(next(i for i in pan_after["items"] if i["id"] == "jaja-l")["qty"], 2,
            "planning must not touch the reserved eggs")

    state_after_record = json.dumps(pan_after, ensure_ascii=False, indent=2)

    # ---- 7. cook ----------------------------------------------------------
    beef_dish = next(d for d in m["dishes"] if d["id"] == "wolowina")
    cooked = {"updated_at": None, "events": []}
    pan_cooked, event = PO.cook_dish(pan_after, beef_dish, WEEK2, WEEK2)
    cooked["events"].append(event)
    cooked["updated_at"] = WEEK2
    PO.write_json(data / "pantry.json", pan_cooked)
    PO.write_json(data / "cooked.json", cooked)

    q_after_record = {i["id"]: i["qty"] for i in pan_after["items"]}
    q_cooked = {i["id"]: i["qty"] for i in pan_cooked["items"]}
    went_down = [k for k in q_cooked if q_cooked[k] < q_after_record[k]]

    r.check(went_down, "cooking must deduct something from the linked pantry items")
    r.check(all(d["for_ingredient"] in {"ground beef", "rice"} for d in event["deductions"]),
            "only this dish's own ingredients may be deducted")
    r.check("jaja-l" not in went_down, "cooking must never draw down the reserved eggs")
    r.equal(len(PO.read_json(data / "cooked.json")["events"]), 1,
            "history must gain exactly one entry")
    r.equal(PO.read_json(data / "cooked.json")["events"][0]["dish_id"], "wolowina",
            "history must name the dish that was cooked")

    # ---- 8. undo ----------------------------------------------------------
    pan_undone = PO.undo_cook(pan_cooked, event)
    PO.write_json(data / "pantry.json", pan_undone)
    r.equal(json.dumps(pan_undone, ensure_ascii=False, indent=2), state_after_record,
            "after undo the pantry must be identical to its state at step 6")

    # And the flow still works after an undo: the same replan comes out the same.
    plan4 = P.build_plan(m, pan_undone, P.load_history(plans_dir=plans), WEEK2,
                         dish_ids=["wolowina", "kurczak", "losos"])
    r.equal({l["name"]: l["amount"] for l in plan4["shopping_list"]["lunch"]}, after_record,
            "replanning after an undo must reproduce step 6's list")


def main():
    r = Report("end-to-end happy path")
    before = fingerprint(REAL_DATA)
    tmp = Path(tempfile.mkdtemp(prefix="e2e-"))
    try:
        suite(r, tmp)
    except Seam as e:
        r.check(False, f"broken handoff: {e}")
    except KeyError as e:
        # Any field this flow reads but no longer exists. Report it as the wiring
        # failure it is, rather than as a traceback the reader has to decode.
        r.check(False, f"a field this flow depends on is missing: {e}. Something was "
                       f"renamed and its consumers were not updated.")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    r.check(fingerprint(REAL_DATA) == before,
            "the real data/ directory was modified — this check must never touch it")
    return r.finish()


if __name__ == "__main__":
    sys.exit(main())
