# Meal Planner

Personal lunch planner. Picks lunches from a menu, balances ~1/3 of daily nutrition,
diffs against the pantry, and fills Frisco / Kuchnie Świata carts (semi-automated,
user approves before checkout). Local-first: plain JSON + a lightweight web app +
Claude Code CLI operating on the same files.

## Data model

Two files, deliberately split so ingredients are priced once and reused:

### `data/ingredients.json` — master ingredient catalog
Each unique ingredient priced once on Frisco (medium-quality shelf). Key fields:
- `brand`, `product`, `pid` (Frisco product id), `url`
- `pack_size` + `unit` (g / ml / szt), `pack_price_pln`
- `unit_price_pln` — price per single base unit (g/ml/szt). This is what dishes multiply by.
- `last_checked` — date the price was captured.

### `data/menu.json` — the lunch menu (all 61 dishes)
`status`:
- `complete` — fully built: ingredients (for 2 portions), verified recipe link,
  step-by-step recipe, calories & macros per portion, computed price, prep time.
- `pending` — chosen candidate, awaiting recipe sourcing + pricing.

Each complete dish has:
- `ingredients[]` — `{ref, qty, unit, note}`, `ref` points at an `ingredients.json` key, **quantities are for 2 portions**.
- `recipe_link`, `recipe_steps[]`, `prep_time_min` (one cooking session, NOT divided per portion).
- `nutrition_per_portion` — `{kcal, protein_g, carbs_g, fat_g}`.
- `price` — `{per_recipe_pln, per_portion_pln, shop}`.
- `rating` (user 1-10 or null = N/A), `photo` (path or null).

## Pricing method
`ingredient cost in a dish = qty_used × unit_price_pln`
`price.per_portion_pln = (sum of ingredient costs) / servings (2)`

Long-life shared staples (rice, oils, sauces, spices) are priced at their full
pack but only the used fraction is charged to a portion — the real cart will
bulk-buy these once and reuse them across dishes (handled later by the planner).

## Nutrition target (lunch = ~1/3 of day)
185 cm, 78→80 kg, trains 3-4×/week, lean bulk. Target ≈ **1000 kcal & ~50 g protein per lunch**
(recompute precisely later). Breakfast/dinner are flexible and tracked separately.

## The site (menu viewer)
`site/index.html` — a self-contained page showing all dishes: filter by cuisine/protein,
search, sort (price / calories / protein / time / rating), and click any dish for the full
recipe, ingredient table (with per-portion cost + which shop), and macros.

**Open it:** just double-click `site/index.html` (or `open site/index.html` on macOS).
No server needed — it reads `site/data.js`, an embedded snapshot of the JSON.

**After editing `data/menu.json` or `data/ingredients.json`, refresh the snapshot:**
```
python3 scripts/build_site_data.py
```

## Pantry (spiżarnia)
Tracks what you have at home. Stored in `data/pantry.json`. Two roles:
- **Trwałe** (long-life lunch staples) — qty on hand; the planner computes shortfalls.
- **Śniadaniowo-kolacyjne** (breakfast/dinner items) — `min`/`docelowy` thresholds; when
  qty < min they appear under **Do kupienia** and get folded into the weekly cart.
Fresh lunch ingredients are not kept permanently — they're added at cart-fill time.

**The pantry page needs the local server** (it reads/writes `data/pantry.json`):
```
python3 scripts/serve.py     # then open http://localhost:8000/
```
- Menu: http://localhost:8000/index.html   ·   Spiżarnia: http://localhost:8000/pantry.html
- Edits autosave to `data/pantry.json` (atomic write via `POST /api/pantry`).
- The menu page still also works by double-clicking `site/index.html` (file://).
- Re-seed an empty pantry: `python3 scripts/seed_pantry.py` (`--force` to overwrite).

## Build status (2026-06-25)
- [x] Architecture, schema, Frisco + Kuchnie Świata price-scraping pipelines (via gstack `browse`)
- [x] All 61 dishes complete, priced & validated; 90-ingredient catalog; Polish recipes; photos
- [x] Menu viewer site (`site/index.html`) with nav bar
- [x] Pantry tracker (`site/pantry.html` + `scripts/serve.py`, `data/pantry.json`)
- [x] Weekly planner (`scripts/plan.py`, `site/plan.html`) — picks 3, diffs pantry, checks Frisco availability
- [ ] Cart filling (semi-auto add to Frisco/KŚ carts from the plan, you approve)

## Weekly planner
Generate a 6-day plan (3 dishes × 2 portions), nutrition-optimised and complete:
```
python3 scripts/plan.py            # best plan
python3 scripts/plan.py --reroll 1 # next-best (rotate)
python3 scripts/plan.py --include bo-kho,pad-thai   # force dishes
```
- Targets ~1000 kcal & ≥50 g protein per lunch; prefers variety (cuisines, proteins)
  and includes a fish/seafood/tofu dish for micronutrient variety when nutritionally viable.
- Builds a full shopping list: lunch ingredients minus what's in the pantry (whole packs),
  plus breakfast/dinner restock (everyday items below their `cel`), grouped by shop with costs.
- Verifies Frisco availability so the cart is fillable.
- Writes `data/plan.json` (+ history in `data/plans/`). View it at
  **http://localhost:8000/plan.html** (Plan tab).

On the Plan page you can:
- **Click a dish** → full detail (recipe, ingredients, costs) — same modal as the menu.
- **⇄ Wymień danie** → pick a replacement; the plan (nutrition + shopping) recomputes.
- **Zaznacz: zrobione** → marks a dish cooked and deducts its ingredients from the pantry
  (open-pack model: a pack only drops when fully used; pantry shows "napoczęte −X%"). Undo refunds.

Interactive planning (in chat): ask me to "ułóż plan" — I propose 3 dishes and ask which to
swap (multiple choice), auto-pick replacements, and loop until you accept, then move to cart filling.

## Scraping notes
Frisco prices read without login/postcode. Product tiles: `.product-box-layout`;
price classes `f-vpc__price-amount--highlighted|emphasized|plain`; per-unit price
(`zł/l`, `zł/kg`) in tile text; pack size derived from `price ÷ per_unit_price`.
Extractor: `scratchpad/extract.js` (run via `browse eval`).
