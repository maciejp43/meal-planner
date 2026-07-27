#!/usr/bin/env python3
"""M5 criteria 1, 2, 3, 4, 5 and 11: the selection rules.

From VERIFIER.md: "This is the rule-heavy milestone. It gets the most automated
coverage, because a wrong plan looks exactly like a right one."

Every case here runs on a **fixture menu, not the real one**, so the assertions
stay pinned to the rule instead of drifting with whatever was added last.

The case that matters most is the portion-weighted average. VERIFIER spells it
out: two 2-portion dishes at 900 kcal plus one 1-portion dish at 1300. The mean
across dishes is ~1033; the mean per lunch is 980. A planner that averages across
dishes passes every other check in this file and is still wrong.
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

from fixtures import EMPTY_PANTRY, Report, dish, menu

import plan as P                                              # noqa: E402


def suite(r):
    # ---- criterion 1: exactly 3 dishes, lunches = sum of portions ------------
    six = menu(*[dish(f"d{i}", 2, 1000) for i in range(6)])
    p = P.build_plan(six, EMPTY_PANTRY, [], "2026-07-27")

    r.equal(len(p["dishes"]), 3, "a plan must hold exactly 3 dishes")
    r.equal(p["lunches"], 6, "6 lunches from three 2-portion dishes")
    r.check("lunches" in p, "the plan must state its lunch count")

    # A 5-lunch week is a valid result, not an error.
    with_single = menu(dish("a", 2, 1000), dish("b", 2, 1000), dish("c", 1, 1000))
    five = P.build_plan(with_single, EMPTY_PANTRY, [], "2026-07-27")
    r.equal(five["lunches"], 5, "2+2+1 portions is a valid 5-lunch week")
    r.check(five["nutrition"]["kcal_ok"], "a 5-lunch week must not be treated as a failure")

    # ---- criterion 2: portion-weighted average, and the kcal gate ------------
    # The fixture VERIFIER names. Dish mean 1033.3, per-lunch mean 980.
    weighted = menu(dish("x", 2, 900), dish("y", 2, 900), dish("z", 1, 1300))
    w = P.build_plan(weighted, EMPTY_PANTRY, [], "2026-07-27")
    r.equal(w["lunches"], 5, "2+2+1 portions is 5 lunches")
    r.equal(w["per_lunch"]["kcal"], 980.0,
            "per-lunch kcal must be weighted by portions (980), "
            "not averaged across dishes (1033.3)")
    r.check(abs(w["per_lunch"]["kcal"] - 1033.3) > 1,
            "the planner is averaging across dishes instead of per lunch")

    # Protein is weighted the same way but is never a gate.
    lean = menu(dish("p", 2, 1000, protein=20), dish("q", 2, 1000, protein=20),
                dish("s", 2, 1000, protein=20))
    low = P.build_plan(lean, EMPTY_PANTRY, [], "2026-07-27")
    r.equal(low["per_lunch"]["protein_g"], 20.0, "protein is reported as measured")
    r.check(low["nutrition"]["kcal_ok"],
            "a pick must never be rejected for low protein — protein is a guideline")
    r.check("protein" not in json.dumps(low["nutrition"]).lower()
            or low["nutrition"].get("protein_note"),
            "the plan should say plainly that protein is reported, not gated")

    # Unsatisfiable band: report failure, never return a pick.
    for label, kcal in [("too high", 2000), ("too low", 300)]:
        impossible = menu(*[dish(f"h{i}", 2, kcal) for i in range(5)])
        try:
            got = P.build_plan(impossible, EMPTY_PANTRY, [], "2026-07-27")
            r.check(False, f"a menu that is entirely {label} returned a pick "
                           f"({got['per_lunch']['kcal']} kcal/lunch) instead of reporting failure")
        except P.PlanError as e:
            r.check("band" in str(e).lower() or "kcal" in str(e).lower(),
                    f"the {label} failure must explain itself, got: {e}")

    # A menu too small to fill a week fails loudly too.
    try:
        P.build_plan(menu(dish("only", 2, 1000)), EMPTY_PANTRY, [], "2026-07-27")
        r.check(False, "a 1-dish menu returned a plan")
    except P.PlanError:
        r.check(True, "")

    # ---- criterion 3: variety ------------------------------------------------
    ids = [d["id"] for d in p["dishes"]]
    r.equal(len(set(ids)), 3, "no dish may repeat within a plan")

    # A forced repeat is refused rather than quietly deduplicated.
    try:
        P.build_plan(six, EMPTY_PANTRY, [], "2026-07-27", dish_ids=["d0", "d0", "d1"])
        r.check(False, "a plan with a repeated dish was accepted")
    except P.PlanError:
        r.check(True, "")

    # Recency: with 6 dishes and 3 to pick, last week's three can all be avoided.
    history = [{"date": "2026-07-20", "dishes": [{"id": "d0"}, {"id": "d1"}, {"id": "d2"}]}]
    fresh = P.build_plan(six, EMPTY_PANTRY, history, "2026-07-27")
    fresh_ids = {d["id"] for d in fresh["dishes"]}
    r.equal(fresh_ids, {"d3", "d4", "d5"},
            "with a big enough menu the pick must avoid last week's dishes")

    # With exactly 3 dishes there is no choice, and that is not a failure.
    tiny = menu(dish("a", 2, 1000), dish("b", 2, 1000), dish("c", 2, 1000))
    repeat_history = [{"date": "2026-07-20",
                       "dishes": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}]
    forced = P.build_plan(tiny, EMPTY_PANTRY, repeat_history, "2026-07-27")
    r.equal(len(forced["dishes"]), 3,
            "when the menu is exactly a week, recency must not block the pick")

    # Cuisine variety is preferred when nutrition is equal.
    varied = menu(
        dish("i1", 2, 1000, cuisine="włoska"), dish("i2", 2, 1000, cuisine="włoska"),
        dish("i3", 2, 1000, cuisine="włoska"), dish("t1", 2, 1000, cuisine="tajska"),
        dish("m1", 2, 1000, cuisine="meksykańska"),
    )
    v = P.build_plan(varied, EMPTY_PANTRY, [], "2026-07-27")
    r.equal(len({d["cuisine"] for d in v["dishes"]}), 3,
            "with equal nutrition the pick should spread across cuisines")

    # ---- criterion 4: price never influences selection ----------------------
    # Identical nutrition and cuisine, wildly different prices. The pick must not move.
    #
    # The prices are arranged to pull AGAINST the tie-break in both directions. A
    # fixture where the cheap dishes are also the ones the tie-break already
    # prefers passes even when price is fully wired into the score — it looks like
    # a test and asserts nothing. So: one menu where the cheap dishes are the ones
    # the tie-break would reject, and one where they are the ones it would choose.
    flat = menu(*[dish(f"c{i}", 2, 1000, price=1.0) for i in range(6)])
    base = [d["id"] for d in P.build_plan(flat, EMPTY_PANTRY, [], "2026-07-27")["dishes"]]

    cheap_at_end = menu(*[dish(f"c{i}", 2, 1000, price=(500.0 if i < 3 else 1.0))
                          for i in range(6)])
    cheap_at_start = menu(*[dish(f"c{i}", 2, 1000, price=(1.0 if i < 3 else 500.0))
                            for i in range(6)])
    uniform_dear = menu(*[dish(f"c{i}", 2, 1000, price=999.0) for i in range(6)])

    for label, m in [("the cheap dishes sort last", cheap_at_end),
                     ("the cheap dishes sort first", cheap_at_start),
                     ("everything equally dear", uniform_dear)]:
        got = [d["id"] for d in P.build_plan(m, EMPTY_PANTRY, [], "2026-07-27")["dishes"]]
        r.equal(got, base, f"price changed the selection ({label}) — it must never be a factor")

    expensive = uniform_dear

    # Price is still reported, since the plan carries it for reference.
    r.check(P.build_plan(expensive, EMPTY_PANTRY, [], "2026-07-27")["price_pln"] > 0,
            "the plan should still report a reference price")

    # ---- criterion 5: no product IDs anywhere in the shopping list ----------
    forbidden_keys = {"pid", "product_id", "productid", "ks_id", "ksid", "sku", "ean",
                      "barcode", "gtin", "product", "article", "item_id", "id"}
    offenders = []

    def scan(node, path="shopping_list"):
        if isinstance(node, dict):
            for k, v in node.items():
                if k.lower() in forbidden_keys:
                    offenders.append(f"{path}.{k}")
                scan(v, f"{path}.{k}")
        elif isinstance(node, list):
            for n, v in enumerate(node):
                scan(v, f"{path}[{n}]")
        elif isinstance(node, str) and node.isdigit():
            offenders.append(f"{path} = {node!r} (numeric-only string)")

    scan(p["shopping_list"])
    r.check(not offenders, f"product-ID-shaped fields reached the shopping list: {offenders}")

    # ---- criterion 11: history is written and read back ---------------------
    tmp = Path(tempfile.mkdtemp(prefix="plan-history-"))
    try:
        first = P.build_plan(six, EMPTY_PANTRY, [], "2026-07-20")
        P.write_json(tmp / "2026-07-20.json", first)

        loaded = P.load_history(plans_dir=tmp)
        r.equal(len(loaded), 1, "the saved plan must be readable back as history")
        r.equal(loaded[0]["date"], "2026-07-20", "history must carry its date")

        second = P.build_plan(six, EMPTY_PANTRY, loaded, "2026-07-27")
        P.write_json(tmp / "2026-07-27.json", second)

        r.equal(len(list(tmp.glob("*.json"))), 2, "both plans must be on disk")
        r.check({d["id"] for d in second["dishes"]}.isdisjoint(
                    {d["id"] for d in first["dishes"]}),
                "the second plan's scoring did not see the first — recency had no effect")

        # Newest first, so recency_penalty's ordering assumption holds.
        both = P.load_history(plans_dir=tmp)
        r.equal([h["date"] for h in both], ["2026-07-27", "2026-07-20"],
                "history must come back newest first")

        # A plan can be excluded by date, so regenerating a week does not
        # score that week against itself.
        r.equal([h["date"] for h in P.load_history(plans_dir=tmp, exclude_date="2026-07-27")],
                ["2026-07-20"], "exclude_date must drop that plan from history")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # ---- swap: a forced pick recomputes nutrition (criterion 10's logic) ----
    swapped = P.build_plan(six, EMPTY_PANTRY, [], "2026-07-27", dish_ids=["d0", "d1", "d2"])
    r.equal([d["id"] for d in swapped["dishes"]], ["d0", "d1", "d2"],
            "a forced pick must be honoured exactly")

    mixed_swap = P.build_plan(
        menu(dish("lo", 2, 700), dish("hi", 2, 1200), dish("mid", 2, 1000)),
        EMPTY_PANTRY, [], "2026-07-27", dish_ids=["lo", "hi", "mid"])
    r.equal(mixed_swap["per_lunch"]["kcal"], 966.7, "a swap must recompute per-lunch nutrition")

    # A swap that leaves the band is allowed but must say so.
    out = P.build_plan(menu(dish("a", 2, 700), dish("b", 2, 700), dish("c", 2, 700)),
                       EMPTY_PANTRY, [], "2026-07-27", dish_ids=["a", "b", "c"])
    r.equal(out["nutrition"]["kcal_ok"], False,
            "a forced pick outside the band must be reported as outside it")


def main():
    r = Report("planner selection rules")
    suite(r)
    return r.finish()


if __name__ == "__main__":
    sys.exit(main())
