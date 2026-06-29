# Meal Planner

Personal lunch planner. Picks lunches from a menu, balances ~1/3 of daily nutrition,
diffs against the pantry, and produces a shopping list of product **names + quantities**
(not fixed product IDs). A separate cart-fill step chooses the concrete products in
Frisco / Kuchnie Świata (semi-automated, you approve before checkout). Local-first:
plain JSON + a lightweight web app + Claude Code CLI operating on the same files.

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
Tracks what you have at home. Stored in `data/pantry.json`. Two kinds of items:
- **Śniadaniowo-kolacyjne** (breakfast/dinner set) — each has a target `cel`. These are the
  ONLY items that auto-top-up: the planner buys enough to reach `cel`. This set is reserved
  for breakfast/dinner, so it's **counted double** — the weekly list buys the `cel` top-up
  PLUS whatever a lunch dish needs of the same item (e.g. eggs), without drawing down the
  breakfast stock.
- **Everything else** (lunch ingredients, durable sauces/oils/spices) — added only AFTER you
  fill the cart, via the `/record-cart` skill, with **no `cel`** (they don't auto-replenish;
  they're bought again only when a plan needs them and the pantry is short). Consumption is
  tracked (cooking deducts them) so future plans know what's already on hand.

**The pantry page needs the local server** (it reads/writes `data/pantry.json`):
```
python3 scripts/serve.py     # then open http://localhost:8000/
```
- Menu: http://localhost:8000/index.html   ·   Spiżarnia: http://localhost:8000/pantry.html
- Edits autosave to `data/pantry.json` (atomic write via `POST /api/pantry`).
- The menu page still also works by double-clicking `site/index.html` (file://).
- Re-seed an empty pantry: `python3 scripts/seed_pantry.py` (`--force` to overwrite).

## Hosting on Vercel (menu + pantry + plan for you & your brother)
The site is deployable to Vercel. Static pages from `site/`, data in **Vercel KV** via
serverless functions in `api/` (`pantry`, `plan`, `cook`), protected by a shared password.
Plan generation + cart filling stay in local Claude, which syncs with the host.

Deploy (one-time):
1. `npx vercel login`
2. From the project: `npx vercel link` then `npx vercel` (creates the project).
3. In the Vercel dashboard → your project → **Storage → Create → KV (Upstash Redis) → Connect**
   (auto-sets `KV_REST_API_URL` / `KV_REST_API_TOKEN`).
4. Set env var **`APP_PASSWORD`** (shared password) — `npx vercel env add APP_PASSWORD` or in the dashboard.
5. `npx vercel --prod` → you get a URL.
6. Regenerate bundled data after menu changes: `python3 scripts/build_api_data.py`.

Use locally with the host as the single source of truth:
```
export MEALPLANNER_API="https://<your>.vercel.app"
export MEALPLANNER_KEY="<APP_PASSWORD>"
python3 scripts/plan.py        # reads the hosted pantry, pushes the plan to the host
```
The hosted Plan page is view-only + "zrobione" (deducts the shared pantry); swapping/generating is local.

## Build status (2026-06-25)
- [x] Architecture, schema, Frisco + Kuchnie Świata price-scraping pipelines (via gstack `browse`)
- [x] All 61 dishes complete, priced & validated; 90-ingredient catalog; Polish recipes; photos
- [x] Menu viewer site (`site/index.html`) with nav bar
- [x] Pantry tracker (`site/pantry.html` + `scripts/serve.py`, `data/pantry.json`)
- [x] Weekly planner (`scripts/plan.py`, `site/plan.html`) — picks 3, diffs pantry, emits a name+quantity shopping list
- [x] Cart filling + pantry recording as separate skills (`/fill-cart`, `/record-cart`)

## Weekly planner
Generate a 6-day plan for **2 people**: 3 dishes × **4 portions each** (2 people × 2 portions) =
12 lunches. Recipes are stored for 2 portions, so the planner scales ingredient needs ×2
(`SERVINGS_MULT` in `plan.py`). Nutrition-optimised and complete:
```
python3 scripts/plan.py            # best plan
python3 scripts/plan.py --reroll 1 # next-best (rotate)
python3 scripts/plan.py --include bo-kho,pad-thai   # force dishes
```
- Targets ~1000 kcal & ≥50 g protein per lunch; prefers variety (cuisines, proteins)
  and includes a fish/seafood/tofu dish for micronutrient variety when nutritionally viable.
- Builds the shopping list as **names + quantities** (not product IDs): lunch ingredients
  minus what the pantry already has (excluding the breakfast set — see Pantry), plus
  breakfast/dinner restock to each item's `cel`, grouped by shop. Pack count + price are
  **estimates only** (from the catalog); the concrete product is chosen later by `/fill-cart`.
- Availability is confirmed during cart-fill, not at plan time.
- Writes `data/plan.json` (+ history in `data/plans/`). View it at
  **http://localhost:8000/plan.html** (Plan tab).

On the Plan page you can:
- **Click a dish** → full detail (recipe, ingredients, costs) — same modal as the menu.
- **⇄ Wymień danie** → pick a replacement; the plan (nutrition + shopping) recomputes.
- **Zaznacz: zrobione** → marks a dish cooked and deducts its ingredients from the pantry
  (open-pack model: a pack only drops when fully used; pantry shows "napoczęte −X%"). Undo refunds.

Interactive planning (in chat): ask me to "ułóż plan" — I propose 3 dishes and ask which to
swap (multiple choice), auto-pick replacements, and loop until you accept, then run `/fill-cart`.

## Cart filling & recording (two skills)
The plan only lists **what** to buy. Filling the cart and saving the pantry are separate:
the cart-fill auto-stages the pantry, but **persisting** the pantry is a separate step you trigger.

- **`/fill-cart`** — reads `data/plan.json`, searches Frisco / KŚ **by product name**, and
  chooses the concrete product itself (reasonable/cheaper option; **buy the bigger value pack for
  popular long-life staples** like soy sauce/oil/rice — better zł/unit; pack must cover the need).
  Adds **only** items on the list — including the breakfast/dinner restock — stops before checkout,
  never pays. On finish it **auto-stages** the cart into `data/pantry_pending.json` but does NOT
  save the pantry. (This skill controls cost now — the catalog no longer pins a product.)
- **`/record-cart`** — run only when you decide. **Commits** `data/pantry_pending.json` into
  `data/pantry.json` as **no-`cel`** tracked items (they don't auto-replenish; future plans
  subtract what's on hand). Breakfast-set items get their qty bumped. Then clears the pending file.

## Scraping notes
Frisco prices read without login/postcode. Product tiles: `.product-box-layout`;
price classes `f-vpc__price-amount--highlighted|emphasized|plain`; per-unit price
(`zł/l`, `zł/kg`) in tile text; pack size derived from `price ÷ per_unit_price`.
Extractor: `scratchpad/extract.js` (run via `browse eval`).
