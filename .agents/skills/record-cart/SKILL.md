---
name: record-cart
description: Commit the cart that /fill-cart staged in data/cart_pending.json into data/pantry.json, with the real product names and real pack sizes. Run ONLY when the user explicitly asks — persisting the pantry is deliberately separate from filling the cart, and never chains from it.
---

# record-cart

Commit `data/cart_pending.json` into `data/pantry.json`. `/fill-cart` staged it; this step
persists it. The logic lives in `scripts/pantry_ops.py` so it is testable — this skill is the
trigger and the review, not a reimplementation.

Read `SCHEMA.md` for both files before running.

## Hard rules

- **Only when the user asks.** If you arrived here straight from `/fill-cart`, or because a cart
  was just filled, **stop and ask.** The three shopping steps — plan, fill, record — are separate
  and never chained. This is a hard requirement, not a preference.
- **Run it after the order has actually arrived**, not after checkout. The pantry claims what is
  in the kitchen; a placed order is not yet in the kitchen. If the user asks earlier, say so and
  let them decide.
- **The pantry holds the real product**: actual name, real pack size read off the product, packs
  bought. Never recipe language, never a catalogue default. `bought_against` is the only place the
  recipe word survives.
- **Recorded items get no target.** `cel: null`, so they never auto-replenish; a future plan
  rebuys them only when it needs them and stock is short. Only the breakfast/dinner set has targets.
- **Nothing is written unless everything validates.** A malformed staged file must leave both
  `pantry.json` and `cart_pending.json` untouched, so the file can be fixed and re-run.

## 1. Confirm the user asked, and that the food is home

Ask if either is unclear. Then check what is staged:

```bash
python3 -c "
import json; d=json.load(open('data/cart_pending.json'))
print(d['plan_date'], len(d['items']), 'items,', len(d['unfilled']), 'unfilled')
for i in d['items']:
    print(f\"  {i['qty']}x {i['pack_size']:g}{i['pack_unit']:<4} {i['product'][:52]:54} {i['for']:6} {i['bought_against'] or i['pantry_item_id']}\")"
```

## 2. Reconcile against the real cart first

**The user edits the cart.** They remove things they already have, change a quantity, swap a
product. The staged file was written before that, so committing it blind records food that was
never bought — and the pantry then tells every future plan it holds things it does not.

Re-read the live cart and fix the staged file before committing:

```bash
browse connect
browse goto https://www.frisco.pl/
browse click '@e5'                # the header's "Mój koszyk" opens the drawer
```

Each cart row's text block ends with an `Usuń` line, which makes the drawer easy to split into
rows. Compare product names and per-line prices against `items`, then:

- **removed line** → drop it from `items`, add it to `unfilled` with the reason
- **quantity changed** → fix `qty` and `price_pln`, and note it on the item
- **different product** → replace `product`, `pack_size`, `pack_unit`; keep `bought_against`

The staged totals must match the cart before you commit. `checks/check_cart_pending.py` re-checks
that everything still traces to the plan.

## 3. Commit

```bash
python3 scripts/pantry_ops.py record
```

It validates the whole staged file first, writes `pantry.json` atomically, and **only then**
deletes `cart_pending.json`. On any validation error it writes nothing, says why, and leaves the
staged file in place.

Top-ups increment the reserved row named by `pantry_item_id` and keep its target. Lunch items
either bump a row that is the same product, same pack and same `bought_against`, or become a new
row with no target.

## 4. Verify and report

```bash
python3 checks/run.py
git diff --stat data/pantry.json
```

Report what was added and what was bumped, and **name every line that was not bought and why** —
an item the user already had at home is information the pantry does not yet hold, and until they
add it, every future plan will list it again.

---

## Notes

- **Read-only on the shops.** Never add to or change a cart here.
- **A line the user removed because they already own it is not recorded.** Nothing was bought, so
  nothing is recorded. Offer to add it to the pantry by hand on the pantry page if they want future
  plans to see it — that is the only way the pantry learns about food bought elsewhere.
- **Cooking is a separate step again.** `python3 scripts/pantry_ops.py cook <dish-id>`, or the
  `ugotowane` button on the plan page. It deducts whole packs at the **nearest** whole pack, so a
  gram out of a spice jar deducts nothing, and it never draws down the reserved set. Every cook
  stores the exact packs it took, so `undo <event-id>` returns the pantry to its precise prior
  state — verified byte-for-byte by `checks/check_cook.py`.
