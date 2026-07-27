"""Fixture builders for the planner and shopping-list checks.

Not a check — `run.py` only globs `check_*.py`, so this file is a library.

The planner checks run on **fixture menus, not the real one**, because the real
menu changes every time a dish is added and a check that moves with it cannot
pin down a rule. These builders make the smallest dish that still exercises the
code paths: real `portions`, real `per_portion`, real `buy` blocks.
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))


def ingredient(name, amount, unit="g", shop="frisco", **kw):
    ing = {
        "name": name,
        "amount": amount,
        "unit": unit,
        "buy": {"amount": amount, "unit": unit},
        "shop": shop,
        "price_pln": 1.0,
        "kcal": 10.0,
        "protein_g": 1.0,
        "nutrition_source": "frisco",
        "product_priced_against": f"FIXTURE {name}",
    }
    if kw.get("flagged"):
        ing.update(shop=None, price_pln=None, kcal=None, protein_g=None, flagged=True)
    if kw.get("to_taste"):
        ing["to_taste"] = True
    if kw.get("optional"):
        ing["optional"] = True
    return ing


def dish(dish_id, portions, kcal, protein=50.0, price=10.0,
         cuisine="fikcyjna", ingredients=None):
    return {
        "id": dish_id,
        "name": f"Dish {dish_id}",
        "cuisine": cuisine,
        "portions": portions,
        "source": "https://example.invalid/",
        "source_note": None,
        "photo": None,
        "time": {"prep_min": 10, "cook_min": 10, "passive_min": 0},
        "rating": None,
        "components": [{
            "name": "Danie",
            "ingredients": ingredients if ingredients is not None
            else [ingredient(f"skladnik-{dish_id}", 100)],
        }],
        "steps": ["Ugotuj."],
        "per_portion": {"kcal": kcal, "protein_g": protein, "price_pln": price},
        "flags": [],
    }


def menu(*dishes):
    return {"updated_at": "2026-07-27", "dishes": list(dishes)}


def pantry_item(name, pack_size, qty, cel=None, unit="g",
                bought_against=None, shop="frisco"):
    return {
        "id": name.lower().replace(" ", "-"),
        "name": name,
        "shop": shop,
        "pack_size": pack_size,
        "pack_unit": unit,
        "qty": qty,
        "cel": cel,
        "set": "sniadania" if cel is not None else None,
        "bought_against": bought_against,
        "added_at": "2026-07-27",
    }


def pantry(*items):
    return {"updated_at": "2026-07-27", "items": list(items)}


EMPTY_PANTRY = {"updated_at": None, "items": []}


class Report:
    """Collects failures so one run names every problem, not just the first."""

    def __init__(self, subject):
        self.subject = subject
        self.failures = []
        self.passed = 0

    def check(self, condition, message):
        if condition:
            self.passed += 1
        else:
            self.failures.append(message)
        return bool(condition)

    def equal(self, actual, expected, message):
        return self.check(actual == expected, f"{message}: got {actual!r}, expected {expected!r}")

    def finish(self):
        if self.failures:
            print(f"FAIL: {len(self.failures)} problem(s) in {self.subject}")
            for f in self.failures:
                print(f"  - {f}")
            return 1
        print(f"OK: {self.subject} — {self.passed} assertions passed.")
        return 0
