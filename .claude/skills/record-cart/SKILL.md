---
name: record-cart
description: Persist the pantry. Commits the cart that /fill-cart already staged in data/pantry_pending.json into data/pantry.json. Run ONLY when the user explicitly asks — saving the pantry is deliberately separate from filling the cart. Bought lunch/durable items are added WITHOUT a target (cel), so they never auto-replenish; they're tracked for consumption so future plans know what's already on hand.
---

# record-cart

Commit the staged cart into `data/pantry.json`. `/fill-cart` already **auto-stages** the cart contents into `data/pantry_pending.json` while building the cart; this step **persists** that into the real pantry. Saving is deliberately **separate** from cart-filling — the user decides when to run it (typically after reviewing / checking out). Do NOT auto-chain it after `/fill-cart`.

## Pantry model (important)
- The pantry normally holds **only** the breakfast/dinner set (`typ: śniadaniowo-kolacyjne`), each with a `cel` (target). Those are the only items that auto-top-up to a target when planning.
- Everything else (lunch ingredients, durable sauces/spices/oils) is added here, AFTER buying, with **`cel: null`**. They do **not** auto-replenish when they run out — they get bought again only when a future plan needs them and the pantry is short.
- Consumption is tracked via `used` / `qty` (see `cook_dish` in `scripts/plan.py`), so future plans subtract what's on hand.

## Steps
1. Confirm the user explicitly asked to save/record now. If this was reached automatically (e.g. right after `/fill-cart`), STOP and ask.
2. Load `data/pantry_pending.json` (staged by `/fill-cart`). If it's missing or stale, optionally use **/browse** (logged in) to re-read the live Frisco / KŚ carts and rebuild the list.
3. For each staged product, map it to a generic ingredient `ref`:
   - Match `data/ingredients.json` by name (the registry is generic: name_pl, unit, category, shop). If no match, record by name (ref stays null).
   - Keep the **real `pack_size` + `unit`** from the staged cart line — this is what cooking/`have` will use, NOT a catalog value (the catalog has no pack size).
4. Upsert into `data/pantry.json` `items`:
   - **Already a breakfast/dinner item** (matching `nazwa`/`ref`): increase its `qty` by the packs bought. Keep its existing `cel`.
   - **Otherwise** add a new item: `{id, nazwa, kategoria, opakowanie (real pack as string e.g. "320 ml"), pack_size (numeric, real), unit, qty (packs bought), typ: "trwałe" for shelf-stable else "świeże", cel: null, ref (or null), sklep, used: 0}`.
   - The numeric `pack_size` is REQUIRED for lunch ingredients (cook deduction & plan `have` use it). Never invent a `cel` for these.
5. Save `data/pantry.json` with an **atomic write** (write `*.tmp` then `os.replace`), matching how `serve.py` / `cook_dish` persist. Update `updated_at`.
6. After a successful save, delete `data/pantry_pending.json` (it's been committed).
7. Report what was added or bumped, and which staged lines (if any) you couldn't map to an ingredient.

## Notes
- Do not fill or change any cart here — read-only on the shops.
- Fresh items (`typ: świeże`) are normally consumed within the week; they exist in the pantry mainly so the current plan's `cook` step can deduct them. Durables (`typ: trwałe`) persist across weeks and are the main reason to record — so the next plan doesn't re-buy soy sauce, oil, spices you already have.
