---
name: record-cart
description: Record what's actually in the Frisco / Kuchnia Świata carts into the pantry (data/pantry.json). Run ONLY when the user explicitly asks — never automatically after fill-cart. Bought lunch/durable items are added WITHOUT a target (cel), so they never auto-replenish; they're tracked for consumption so future plans know what's already on hand.
---

# record-cart

Transcribe the real cart contents into `data/pantry.json`. This is a **separate, user-triggered** step. Do NOT chain it after `/fill-cart` — the user decides when to run it (typically after reviewing / checking out).

## Pantry model (important)
- The pantry normally holds **only** the breakfast/dinner set (`typ: śniadaniowo-kolacyjne`), each with a `cel` (target). Those are the only items that auto-top-up to a target when planning.
- Everything else (lunch ingredients, durable sauces/spices/oils) is added here, AFTER buying, with **`cel: null`**. They do **not** auto-replenish when they run out — they get bought again only when a future plan needs them and the pantry is short.
- Consumption is tracked via `used` / `qty` (see `cook_dish` in `scripts/plan.py`), so future plans subtract what's on hand.

## Steps
1. Confirm the user explicitly asked to record the cart now. If this was reached automatically, STOP and ask.
2. Use **/browse** (logged in) to read the actual cart on each shop:
   - Frisco cart and Kuchnia Świata cart — list every product, pack size, and quantity actually in the cart.
3. For each bought product, map it to an ingredient:
   - Try to match `data/ingredients.json` by `pid`/`ks_id` or by name → get the `ref`, `pack_size`, `unit`, `category`.
   - If no catalog match, record it by name (ref stays null).
4. Upsert into `data/pantry.json` `items`:
   - **Already a breakfast/dinner item** (matching `nazwa`/`ref`): increase its `qty` by the packs bought. Keep its existing `cel`.
   - **Otherwise** add a new item: `{id, nazwa, kategoria, opakowanie (pack size as string), qty (packs bought), typ: "trwałe" for shelf-stable else "świeże", cel: null, ref (or null), produkt_sklep (pid/ks_id), sklep, used: 0}`.
   - Never invent a `cel` for these.
5. Save `data/pantry.json` with an **atomic write** (write `*.tmp` then `os.replace`), matching how `serve.py` / `cook_dish` persist. Update `updated_at`.
6. Report what was added or bumped, and which cart lines (if any) you couldn't map to an ingredient.

## Notes
- Do not fill or change any cart here — read-only on the shops.
- Fresh items (`typ: świeże`) are normally consumed within the week; they exist in the pantry mainly so the current plan's `cook` step can deduct them. Durables (`typ: trwałe`) persist across weeks and are the main reason to record — so the next plan doesn't re-buy soy sauce, oil, spices you already have.
