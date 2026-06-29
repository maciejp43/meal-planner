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
   - **Add the breakfast/dinner restock too** (items with `source: "śniadania/kolacje"`). They now sit in the `frisco` group and must be added online to top the set up to each `cel` — do NOT skip them. (Past miss: the breakfast set wasn't filled.)
   - `ręcznie` items (no shop) are bought in a physical store — list them for the user, don't try to add online.
   - Quantities reflect **4 portions per dish (2 people × 2)** — the plan already scaled them; just buy what the list says.
2. Use the **/browse** skill for all browsing (never the chrome MCP tools). Confirm the browser is logged in with a delivery postcode set:
   - Frisco: guest add-to-cart silently fails (cart stays 0,00 zł, `needPostcode`). If not logged in, `browse handoff` so the user logs in + sets postcode, then `resume`.
3. For each shop, for each item:
   - Search by the item's **`nazwa`** (Frisco: `https://www.frisco.pl/q,<urlenc>/stn,searchResults`; KŚ: `https://sklep.kuchnieswiata.com.pl/search.php?text=<urlenc>`).
   - **Choose a product** with these rules (this is where cost is controlled):
     - Must be the right ingredient and form (e.g. "udo z kurczaka" not "filet"; "boczek bez skóry" not parzony).
     - Pick a **reasonable / cheaper** option — own-brand or mid-price is fine. Do NOT default to the premium shelf.
     - The pack must **cover the needed quantity** (`to_buy` for lunch items, in `unit`; for breakfast items use the `packs` count).
     - **Big packs are fine** for długo-trwałe (sauces, oils, spices, rice) and when no smaller size exists — leftovers go to the freezer/shelf. Do not over-optimize pack size or split into many small packs.
     - **For a popular, long-life recipe staple (soy sauce, fish sauce, oil, sugar, vinegar, rice, tamarind/other pastes), deliberately buy the BIGGER value pack** — better zł/unit, and you'll reuse it across many weeks. Don't grab the smallest bottle just because the week needs little. (E.g. a 1 L soy sauce over a 150 ml one.)
     - Fresh produce sold loose / by piece: pick the smallest unit that covers the need.
   - Add to cart (Frisco button `.cart-button_add` "Do koszyka"; stepper `.cart-button_inputs`). Set quantity to the number of packs that covers the need: `packs = ceil(to_buy / chosen_pack_size)` for lunch items; the `packs` field for breakfast items.
4. After all items: report a table per shop — item → product chosen, pack size, qty added, price — plus the cart subtotal and grand total. Flag anything you could not find or had to substitute. Compare the real total to the plan's estimate.
5. **Auto-stage the pantry (do NOT save it).** Write the ACTUAL cart contents to `data/pantry_pending.json` — for each chosen product read its **real pack size from the cart/tile** (Frisco shows the net amount, e.g. "320 g", "1 kg", "10 szt"): `{nazwa, ref (mapped to the generic registry by name, else null), pack_size (numeric, real), unit, qty (packs in cart), opakowanie (string e.g. "320 ml"), sklep, typ}`. The pantry must reflect what you actually bought (e.g. coconut water "320 ml ×2"), NOT a catalog default. **Do NOT modify `data/pantry.json` here** — persisting is a separate step (`/record-cart`).
6. **STOP.** Tell the user the carts are ready to review; they check out themselves, and later run `/record-cart` to commit the staged pantry.

## Operational notes (observed)
- **Frisco search puts sponsored / ad tiles at the TOP** (Coca-Cola, Oreo, Melvit ryż…). Never just take the first tile — match by product-name keywords and exclude wrong forms (e.g. filet "pieczony"/"marynowany" when you want raw; juice "woda kokosowa jabłko-…" when you want pure). Verify each add via the cart counter.
- **Picking the cheapest keyword match alone misfires badly on fresh produce / generic words**: "jabłka" → HiPP baby-food jar or Kubuś juice; "ogórek" → YOPE dish soap; "ser żółty" → grated not slices. For fresh produce require the **FRISCO FRESH** brand (or a variety name) and exclude juice/mus/napój/dla dzieci/płyn/mycia/żel. Sanity-check the chosen product name is actually the food you meant.
- Frisco add-to-cart button `.cart-button_add`; in-cart tile shows a stepper (`.cart-button_quantity` + two `.cart-button__button`: left = minus, right = plus). Decrement to 0 to remove.
- Frisco add needs login + postcode (guest cart stays 0,00 zł). The headless daemon usually isn't logged in — use `browse connect` (stop the headless daemon first if port 34567 is busy) to attach to the user's real Chrome where they're already logged in.
- **KŚ cart lives at `basketedit.php`** (not `basket.php`, which 404s). Add via `#projector_button_basket`; a single "Dodaj do koszyka" can register late — verify the header counter ("Listy zakupowe N  X zł") and DON'T click again (you'll add duplicates). Each line has its own "Usuń z koszyka"; refs shift after each removal, so re-snapshot between removals.
- If a listed item is genuinely unavailable on Frisco, check KŚ (it carries Asian specialty pastes, e.g. tamarind); report and only substitute with user approval.
