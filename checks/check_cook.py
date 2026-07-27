#!/usr/bin/env python3
"""M7 criteria 6, 7 and 8: cooking a dish deducts, and undo puts it back exactly.

From VERIFIER.md:

    Cook a fixture dish, assert the expected pantry deltas on the linked items and
    nothing else. Then undo and assert the pantry is byte-identical to before the cook.
    Round-tripping is the cheap way to catch deduction bugs.

    Reject if: Cook -> undo doesn't return the pantry to its exact prior state.

"Byte-identical" is a strict bar and a deliberate one. It rules out an undo that refunds
the right packs but leaves `updated_at` moved, or that reorders rows — the sort of drift
that is invisible for weeks and then produces a shopping list nobody can explain.

The other rule under test is that a lunch may never draw down the reserved
breakfast/dinner set, the same rule the plan's diff follows.
"""

import json
import sys

from fixtures import Report, dish, ingredient, pantry, pantry_item

import pantry_ops as P                                        # noqa: E402

TODAY = "2026-08-03"


def suite(r):
    # ---- the rounding rule: nearest whole pack, half up ---------------------
    for need, pack, want, why in [
        (282.17, 400, 1, "282 g of a 400 g pack is most of it — 1 pack gone"),
        (454.0, 550, 1, "454 g of a 550 g pack"),
        (1.02, 15, 0, "1 g of a 15 g spice jar leaves the jar in the pantry"),
        (56.43, 200, 0, "56 g of a 200 g pack is under a third — keep it"),
        (200.0, 400, 1, "exactly half rounds up"),
        (199.0, 400, 0, "just under half rounds down"),
        (800.0, 400, 2, "two whole packs"),
        (0.0, 400, 0, "no need, no deduction"),
    ]:
        r.equal(P.packs_for(need, pack), want, f"packs_for({need}, {pack}): {why}")
    r.equal(P.packs_for(100, 0), 0, "a zero pack size must not divide by zero")

    # ---- criteria 6 and 7: deduct via the link, and nothing else -------------
    d = dish("chili", 2, 1000, ingredients=[
        ingredient("ground beef", 282.17),
        ingredient("coriander seed", 1.02),
        ingredient("red kidney beans", 225.73),
        ingredient("sichuan pepper", 2, flagged=True),
    ])
    pan = pantry(
        pantry_item("SOKOŁÓW Mięso mielone wołowe 400 g", 400, 2, bought_against="ground beef"),
        pantry_item("KAMIS Kolendra 15 g", 15, 1, bought_against="coriander seed"),
        pantry_item("ROLNIK Fasola czerwona 400 g", 400, 3, bought_against="red kidney beans"),
        pantry_item("JAJA L 10 szt.", 10, 3, cel=2, unit="szt", bought_against="eggs"),
        pantry_item("APETINA Cheddar 200 g", 200, 1, bought_against="cheddar cheese"),
    )
    before = json.loads(json.dumps(pan))
    after, event = P.cook_dish(pan, d, TODAY)
    q = {i["name"]: i["qty"] for i in after["items"]}

    r.equal(q["SOKOŁÓW Mięso mielone wołowe 400 g"], 1, "282 g of beef consumes 1 of 2 packs")
    r.equal(q["ROLNIK Fasola czerwona 400 g"], 2, "226 g of beans consumes 1 of 3 cans")
    r.equal(q["KAMIS Kolendra 15 g"], 1, "1 g of coriander seed consumes no jar")
    r.equal(q["APETINA Cheddar 200 g"], 1,
            "an ingredient this dish does not use must not be touched")
    r.equal(q["JAJA L 10 szt."], 3, "the reserved eggs must be untouched")
    r.equal(before, pan, "cook_dish must not mutate the pantry it was given")

    linked = {dd["for_ingredient"]: dd["packs"] for dd in event["deductions"]}
    r.equal(linked, {"ground beef": 1, "red kidney beans": 1},
            "only the linked items this dish uses may be deducted")
    r.check(all(dd["pantry_item_id"] for dd in event["deductions"]),
            "each deduction must name the pantry item it came from")
    r.equal(event["portions"], 2, "the event records the dish's own portion count")
    r.equal(event["dish_id"], "chili", "the event records which dish")
    r.equal(event["date"], TODAY, "the event records when")

    # A flagged ingredient was never bought, so it is not a shortfall to chase.
    shortfall_names = {s["ingredient"] for s in event["shortfalls"]}
    r.check("sichuan pepper" not in shortfall_names,
            "a flagged ingredient must not be reported as a pantry shortfall")

    # ---- the reserved set is never drawn down, even when it is the only stock -
    egg_dish = dish("omlet", 2, 1000, ingredients=[ingredient("eggs", 6, "szt")])
    egg_pan = pantry(pantry_item("JAJA L 10 szt.", 10, 3, cel=2, unit="szt",
                                 bought_against="eggs"))
    egg_after, egg_event = P.cook_dish(egg_pan, egg_dish, TODAY)
    r.equal(egg_after["items"][0]["qty"], 3,
            "cooking must not draw down the reserved breakfast eggs")
    r.equal(egg_event["deductions"], [], "no deduction is possible from reserved stock")
    r.check(any("reserved" in s["reason"] for s in egg_event["shortfalls"]),
            "the shortfall must say the stock was reserved, not that it was missing")

    # ---- a genuine shortage is reported, not silently absorbed ---------------
    short_pan = pantry(pantry_item("Beef 400 g", 400, 1, bought_against="ground beef"))
    short_dish = dish("big", 2, 1000, ingredients=[ingredient("ground beef", 1200)])
    short_after, short_event = P.cook_dish(short_pan, short_dish, TODAY)
    r.equal(short_after["items"][0]["qty"], 0, "what was there is used")
    r.check(short_event["shortfalls"], "a shortage must be reported")
    r.equal(sum(dd["packs"] for dd in short_event["deductions"]), 1,
            "only the packs that existed may be deducted")
    r.check(short_after["items"][0]["qty"] >= 0, "quantities must never go negative")

    # ---- criterion 8: cook -> undo is byte-identical ------------------------
    for label, (dd, pp) in {
        "the ordinary case": (d, pan),
        "a shortage": (short_dish, short_pan),
        "nothing deducted": (egg_dish, egg_pan),
    }.items():
        original = json.loads(json.dumps(pp))
        original["updated_at"] = "2026-07-01"        # deliberately NOT today
        canon = json.dumps(original, ensure_ascii=False, indent=2, sort_keys=False)

        cooked_pan, ev = P.cook_dish(original, dd, TODAY)
        undone = P.undo_cook(cooked_pan, ev)

        r.equal(json.dumps(undone, ensure_ascii=False, indent=2, sort_keys=False), canon,
                f"cook then undo must leave the pantry byte-identical ({label})")

    # Two cooks then two undos, unwound in reverse, must also land exactly back.
    original = json.loads(json.dumps(pan))
    original["updated_at"] = "2026-07-01"
    canon = json.dumps(original, ensure_ascii=False, indent=2)
    p1, e1 = P.cook_dish(original, d, TODAY)
    p2, e2 = P.cook_dish(p1, d, TODAY, existing_ids={e1["id"]})
    r.check(e1["id"] != e2["id"], "cooking the same dish twice in a day needs distinct ids")
    back = P.undo_cook(P.undo_cook(p2, e2), e1)
    r.equal(json.dumps(back, ensure_ascii=False, indent=2), canon,
            "two cooks undone in reverse must restore the pantry exactly")

    # Undoing when the item is gone must refuse rather than half-refund.
    p3, e3 = P.cook_dish(pan, d, TODAY)
    p3["items"] = [i for i in p3["items"] if i["id"] != e3["deductions"][0]["pantry_item_id"]]
    try:
        P.undo_cook(p3, e3)
        r.check(False, "undo succeeded even though a deducted item no longer exists")
    except P.CookError:
        r.check(True, "")

    # Undo replays stored deltas, so changing a pack size afterwards cannot skew it.
    p4, e4 = P.cook_dish(pan, d, TODAY)
    for i in p4["items"]:
        i["pack_size"] = 999
    undone4 = P.undo_cook(p4, e4)
    q4 = {i["name"]: i["qty"] for i in undone4["items"]}
    r.equal(q4["SOKOŁÓW Mięso mielone wołowe 400 g"], 2,
            "undo must replay the recorded packs, not recompute from a changed pack size")


def main():
    r = Report("cook and undo")
    suite(r)
    return r.finish()


if __name__ == "__main__":
    sys.exit(main())
