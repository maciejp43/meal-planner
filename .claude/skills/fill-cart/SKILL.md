---
name: fill-cart
description: Fill the Frisco and Kuchnia Świata online carts from the current weekly plan's shopping list. Searches each shop BY PRODUCT NAME and chooses the concrete product itself. Adds only items on the list, stops before checkout, never pays, and never touches the pantry.
---

# fill-cart

Fill the online carts from `data/plan.json` → `shopping`. The plan gives **names + quantities only**; YOU choose the concrete product in the shop. This is the only place product choice happens — the plan deliberately does not pin product IDs.

## Hard rules
- **Only add items that are on `plan.json.shopping`.** Never add anything else. If you think something is missing, report it — do not add it. (This is what stopped working before: off-plan items like sos ostrygowy and Kuchnia Świata pastes ended up in the cart because filling was done from raw recipes, not from this list.)
- **Stop before checkout. Never pay, never confirm an order.**
- **Do not modify the pantry.** Recording bought items into the pantry is a separate, user-triggered step (`/record-cart`). Do not run it here.

## Steps
1. Load `data/plan.json`. Read `shopping.frisco`, `shopping.kuchnie_swiata`, `shopping.ręcznie`.
   - `ręcznie` items (no shop) are bought in a physical store — list them for the user, don't try to add online.
2. Use the **/browse** skill for all browsing (never the chrome MCP tools). Confirm the browser is logged in with a delivery postcode set:
   - Frisco: guest add-to-cart silently fails (cart stays 0,00 zł, `needPostcode`). If not logged in, `browse handoff` so the user logs in + sets postcode, then `resume`.
3. For each shop, for each item:
   - Search by the item's **`nazwa`** (Frisco: `https://www.frisco.pl/q,<urlenc>/stn,searchResults`; KŚ: `https://sklep.kuchnieswiata.com.pl/search.php?text=<urlenc>`).
   - **Choose a product** with these rules (this is where cost is controlled):
     - Must be the right ingredient and form (e.g. "udo z kurczaka" not "filet"; "boczek bez skóry" not parzony).
     - Pick a **reasonable / cheaper** option — own-brand or mid-price is fine. Do NOT default to the premium shelf.
     - The pack must **cover the needed quantity** (`to_buy` for lunch items, in `unit`; for breakfast items use the `packs` count).
     - **Big packs are fine** for długo-trwałe (sauces, oils, spices, rice) and when no smaller size exists — leftovers go to the freezer/shelf. Do not over-optimize pack size or split into many small packs.
     - Fresh produce sold loose / by piece: pick the smallest unit that covers the need.
   - Add to cart (Frisco button `.cart-button_add` "Do koszyka"; stepper `.cart-button_inputs`). Set quantity to the number of packs that covers the need: `packs = ceil(to_buy / chosen_pack_size)` for lunch items; the `packs` field for breakfast items.
4. After all items: report a table per shop — item → product chosen, pack size, qty added, price — plus the cart subtotal and grand total. Flag anything you could not find or had to substitute. Compare the real total to the plan's estimate.
5. **STOP.** Tell the user the carts are ready to review; they check out themselves, and later run `/record-cart` when they want bought items written into the pantry.

## Notes
- Frisco add-to-cart needs login + postcode; KŚ likewise for a real cart.
- If a listed item is genuinely unavailable, report it and suggest the closest substitute — but only add a substitute if the user approves.
