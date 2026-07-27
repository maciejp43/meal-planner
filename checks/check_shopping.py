#!/usr/bin/env python3
"""M5 criteria 6, 7, 8 and 9: the pantry diff and the shopping list.

From VERIFIER.md: "Includes the specific case that broke last time: a lunch dish
needing an ingredient the breakfast set also holds (eggs). Assert the breakfast
stock is untouched and the full lunch need is on the list. Assert coverage: every
planned ingredient is have-or-buy."

The eggs case is the one this file is really for. The reserved set is a promise
that a lunch will never eat the food breakfast depends on, and the failure is
silent: the plan looks complete, the list looks short, and the eggs are simply
gone by Wednesday. So the test is deliberately adversarial — the breakfast eggs
even carry a `bought_against` link to the lunch ingredient's exact name, so the
only thing standing between them and the diff is the reserved rule itself.
"""

import sys

from fixtures import Report, dish, ingredient, menu, pantry, pantry_item

import plan as P                                              # noqa: E402

CART_UNITS = {"g", "ml", "szt"}


def suite(r):
    # ---- criterion 6: summed recipe amounts, cart-actionable, no rounding ----
    two_dishes = menu(
        dish("a", 2, 1000, ingredients=[ingredient("olive oil", 150, "ml"),
                                        ingredient("rice", 200)]),
        dish("b", 2, 1000, ingredients=[ingredient("olive oil", 150, "ml")]),
        dish("c", 2, 1000, ingredients=[ingredient("rice", 50)]),
    )
    sl = P.shopping_list(two_dishes["dishes"], pantry())
    lines = {l["name"]: l for l in sl["lunch"]}

    r.equal(lines["olive oil"]["amount"], 300, "150 ml + 150 ml must sum to 300 ml")
    r.equal(lines["olive oil"]["unit"], "ml", "the unit must survive summing")
    r.equal(lines["rice"]["amount"], 250, "200 g + 50 g must sum to 250 g")
    r.equal(sorted(lines["olive oil"]["dishes"]), ["a", "b"],
            "a line must name every dish that needs it")

    for line in sl["lunch"]:
        r.check(line["unit"] in CART_UNITS,
                f"{line['name']}: unit {line['unit']!r} is not cart-actionable")

    # No pack rounding: an odd amount stays odd.
    odd = menu(dish("o", 2, 1000, ingredients=[ingredient("cumin", 3.5)]),
               dish("p", 2, 1000, ingredients=[ingredient("cumin", 1.2)]),
               dish("q", 2, 1000, ingredients=[ingredient("salt", 5)]))
    odd_sl = P.shopping_list(odd["dishes"], pantry())
    cumin = next(l for l in odd_sl["lunch"] if l["name"] == "cumin")
    r.equal(cumin["amount"], 4.7,
            "the plan must not round to a pack size — that is cart-fill's job")

    # ---- criterion 7: the eggs case. Reserved stock is never drawn down ------
    egg_menu = menu(
        dish("omlet", 2, 1000, ingredients=[ingredient("eggs", 6, "szt")]),
        dish("x", 2, 1000), dish("y", 2, 1000),
    )
    # Adversarial: the breakfast eggs are linked to the very ingredient name the
    # lunch dish needs, and there is plenty of stock. Only `cel` protects them.
    egg_pantry = pantry(
        pantry_item("WYBIEGANE KURY Jaja L 10 szt.", 10, 3, cel=2, unit="szt",
                    bought_against="eggs"),
    )
    before = [dict(i) for i in egg_pantry["items"]]
    egg_sl = P.shopping_list(egg_menu["dishes"], egg_pantry)
    egg_line = next((l for l in egg_sl["lunch"] if l["name"] == "eggs"), None)

    r.check(egg_line is not None,
            "the lunch's eggs vanished from the list — the reserved set was raided")
    if egg_line:
        r.equal(egg_line["amount"], 6,
                "the FULL lunch need must be listed; reserved eggs may not offset it")
        r.check("had" not in egg_line,
                "the diff claimed reserved eggs were already on hand")
    r.equal(egg_pantry["items"], before,
            "planning must not mutate the pantry — deduction happens at cook time")

    # A cart-recorded item (no target) *does* reduce the need.
    open_pantry = pantry(
        pantry_item("JAJA 10 szt.", 10, 1, cel=None, unit="szt", bought_against="eggs"),
    )
    open_sl = P.shopping_list(egg_menu["dishes"], open_pantry)
    r.check(not any(l["name"] == "eggs" for l in open_sl["lunch"]),
            "10 unreserved eggs cover a need of 6, so nothing should be bought")
    covered = next((l for l in open_sl["covered"] if l["name"] == "eggs"), None)
    r.check(covered is not None, "a fully covered ingredient must appear under 'covered'")
    if covered:
        r.equal(covered["had"]["amount"], 6, "'covered' must record how much was supplied")

    # Partial stock reduces the line rather than clearing it.
    part = pantry(pantry_item("RYŻ 100 g", 100, 1, cel=None, bought_against="rice"))
    part_sl = P.shopping_list(two_dishes["dishes"], part)
    rice = next(l for l in part_sl["lunch"] if l["name"] == "rice")
    r.equal(rice["amount"], 150, "250 g needed minus 100 g on hand leaves 150 g")
    r.equal(rice["had"]["amount"], 100, "the line must say what the pantry supplied")

    # A unit mismatch is not guessed at. Comparing 1 szt to grams is not possible.
    mism = pantry(pantry_item("RYŻ 1 worek", 1, 5, cel=None, unit="szt",
                              bought_against="rice"))
    mism_sl = P.shopping_list(two_dishes["dishes"], mism)
    rice2 = next(l for l in mism_sl["lunch"] if l["name"] == "rice")
    r.equal(rice2["amount"], 250,
            "a pantry item in a different unit must not silently reduce the need")

    # Zero stock is not stock.
    empty_item = pantry(pantry_item("RYŻ 500 g", 500, 0, cel=None, bought_against="rice"))
    zero_sl = P.shopping_list(two_dishes["dishes"], empty_item)
    r.equal(next(l for l in zero_sl["lunch"] if l["name"] == "rice")["amount"], 250,
            "an item at qty 0 must not reduce anything")

    # An unrelated pantry item must not match by accident.
    unrelated = pantry(pantry_item("RYŻ 500 g", 500, 2, cel=None, bought_against="risotto rice"))
    un_sl = P.shopping_list(two_dishes["dishes"], unrelated)
    r.equal(next(l for l in un_sl["lunch"] if l["name"] == "rice")["amount"], 250,
            "matching is on the exact recorded ingredient name, not a fuzzy guess")

    # An item never linked to an ingredient cannot cover one.
    unlinked = pantry(pantry_item("RYŻ 500 g", 500, 2, cel=None, bought_against=None))
    unl_sl = P.shopping_list(two_dishes["dishes"], unlinked)
    r.equal(next(l for l in unl_sl["lunch"] if l["name"] == "rice")["amount"], 250,
            "an item with no bought_against link cannot cover an ingredient")

    # ---- criterion 8: list = breakfast top-up + full lunch need --------------
    mixed_pantry = pantry(
        pantry_item("JAJA 10 szt.", 10, 1, cel=3, unit="szt", bought_against="eggs"),
        pantry_item("SKYR 450 g", 450, 2, cel=2, bought_against=None),
        pantry_item("OLEJ 1000 ml", 1000, 1, cel=None, unit="ml",
                    bought_against="olive oil"),
    )
    m_sl = P.shopping_list(two_dishes["dishes"], mixed_pantry)
    topup = {l["name"]: l for l in m_sl["pantry_topup"]}

    r.check("JAJA 10 szt." in topup, "an item below its target must be topped up")
    r.equal(topup["JAJA 10 szt."]["packs"], 2, "cel 3 minus qty 1 is 2 packs")
    r.check("SKYR 450 g" not in topup, "an item already at its target needs no top-up")
    for line in m_sl["pantry_topup"]:
        r.check(isinstance(line["packs"], int) and line["packs"] > 0,
                f"{line['name']}: top-up must be a positive whole number of packs")
        r.check("pack_size" in line and "pack_unit" in line,
                f"{line['name']}: a top-up line must restate its pack size")

    # The unreserved oil covers the lunch oil; the reserved eggs do not appear as
    # a lunch line at all here because no planned dish needs eggs.
    r.check(not any(l["name"] == "olive oil" for l in m_sl["lunch"]),
            "1000 ml of unreserved oil covers a 300 ml need")

    # ---- criterion 9: nothing silently disappears ---------------------------
    full = menu(
        dish("f1", 2, 1000, ingredients=[
            ingredient("chicken", 500), ingredient("salt", 5, to_taste=True),
            ingredient("sichuan pepper", 2, flagged=True),
        ]),
        dish("f2", 2, 1000, ingredients=[
            ingredient("lemon", 1, "szt", optional=True), ingredient("chicken", 200),
        ]),
        dish("f3", 2, 1000, ingredients=[ingredient("rice", 100)]),
    )
    f_pantry = pantry(pantry_item("RYŻ 500 g", 500, 1, cel=None, bought_against="rice"))
    f_sl = P.shopping_list(full["dishes"], f_pantry)

    planned = {ing["name"]
               for d in full["dishes"] for c in d["components"] for ing in c["ingredients"]}
    accounted = {l["name"] for section in ("lunch", "covered", "unavailable")
                 for l in f_sl[section]}
    r.equal(accounted, planned,
            "every planned ingredient must be on the list, covered, or flagged unavailable")

    # A flagged ingredient is listed as unavailable, not dropped and not "free".
    unavail = {l["name"]: l for l in f_sl["unavailable"]}
    r.check("sichuan pepper" in unavail,
            "an ingredient in neither shop must still be shown, not dropped")
    if "sichuan pepper" in unavail:
        r.equal(unavail["sichuan pepper"]["shop"], None,
                "an unavailable line has no shop")
        r.check(not any(l["name"] == "sichuan pepper" for l in f_sl["lunch"]),
                "an unavailable ingredient must not sit in the buy list with no shop")

    # Optional and to-taste ingredients are listed but marked as such.
    f_lines = {l["name"]: l for l in f_sl["lunch"]}
    r.check(f_lines.get("salt", {}).get("optional") is True,
            "a to-taste ingredient must be listed and marked optional")
    r.check(f_lines.get("lemon", {}).get("optional") is True,
            "an optional ingredient must be listed and marked optional")

    # Required in one dish beats optional in another.
    both = menu(
        dish("g1", 2, 1000, ingredients=[ingredient("salt", 5, to_taste=True)]),
        dish("g2", 2, 1000, ingredients=[ingredient("salt", 6)]),
        dish("g3", 2, 1000),
    )
    b_sl = P.shopping_list(both["dishes"], pantry())
    salt = next(l for l in b_sl["lunch"] if l["name"] == "salt")
    r.equal(salt["amount"], 11, "amounts sum across dishes regardless of optionality")
    r.check(not salt.get("optional"),
            "an ingredient required by one dish must not be marked optional")

    # An ingredient with no buy block cannot be shopped for, so it must not pass
    # silently — that is exactly how something disappears.
    broken = menu(dish("bad", 2, 1000), dish("ok1", 2, 1000), dish("ok2", 2, 1000))
    del broken["dishes"][0]["components"][0]["ingredients"][0]["buy"]
    try:
        P.shopping_list(broken["dishes"], pantry())
        r.check(False, "an ingredient with no buy amount was silently skipped")
    except P.PlanError:
        r.check(True, "")

    # ---- the whole thing, through build_plan --------------------------------
    p = P.build_plan(full, mixed_pantry, [], "2026-07-27")
    for section in ("lunch", "pantry_topup", "covered", "unavailable"):
        r.check(section in p["shopping_list"],
                f"the plan's shopping list is missing its {section!r} section")


def main():
    r = Report("shopping list and pantry diff")
    suite(r)
    return r.finish()


if __name__ == "__main__":
    sys.exit(main())
