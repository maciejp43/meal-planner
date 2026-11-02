# Hosted state and pantry minimums (2026-11-02)

Hosted mode stores the JSON documents in the single Postgres `meal_state` row:
`id=1`, `documents` JSONB keyed by relative data-file path, `revision` and
`updated_at`. Mutations lock the row and commit all changed documents together.
Explicit seeding inserts only when absent. Local mode retains atomic JSON writes.

Staple definitions support `category` (one of `pantry_model.CATEGORIES`),
`listed` (fixed status), and optional `minimum: {amount, unit}` in g/ml/szt.
Missing/null minimum means unset. Compatible recorded stock is summed from whole
packs. The pantry API exposes category, fixed status, on-hand amount and shortage.
`POST /api/pantry/settings` accepts `{name, category, fixed, minimum}` atomically.
Purchasing preferences still use inverse `buy_self`; the UI checkbox is `Kup`.
Known weekly shopping uses `max(requirement, minimum) - stock`, clamped at zero.
Unknown recipe demand remains unknown; its minimum shortage is exposed separately.

---

# Pantry list removal (2026-11-02)

A staple may include `listed: false` after explicit removal. Omitted/true keeps the
permanent zero-stock row. The definition and aliases still canonicalize recipe and
shopping names, and purchasing preferences remain. `POST /api/pantry/remove-ingredient`
with `{name}` deletes all matching stock records and sets listed=false in one atomic
pantry write. Later real stock for that ingredient is visible among other supplies.
Recipe saves must not automatically relist removed definitions.

---

# Meal library / pantry additions (2026-11-01)

`week.json.recipes` now supports `meal_type` (`breakfast`, `snack` for shakes,
`lunch`, `dinner`) and `recipe_status: "draft"`. Drafts have ingredient names with
`grams: null`, `food_id: null`, no fabricated yield/times/instructions. All nutrients
and required shopping totals remain unknown until the recipe is completed.
`legacy_dish_id` references an unchanged dish in `menu.json`: saved kcal/protein
and original buying quantities are read live. Other nutrients stay unknown.
The first five lunch slots preserve the saved lunch selection; weekends are empty.

`pantry.json.staples` holds persistent `{id, name, aliases}` ingredient definitions,
not product stock. Aliases are explicit equivalences, never fuzzy matches or unit
conversions. `items` remains actual products with whole-pack quantities. Grouping
uses `bought_against`; the same shared ingredient appears only in staples. Zero
lunch items remain on disk for undo but are omitted from the visible lunch group.
`purchase_preferences` maps canonical ingredient names to `true` (buy myself) or
`false` (online). The preference survives depletion and replenishment. New stock
can be recorded through the pantry form with actual name/pack size/unit; unknown
stock is not automatically created from a recipe ingredient.

`GET /api/pantry` returns the document and grouped view. New write endpoints:
`/api/pantry/preference` (`name`, boolean `buy_self`), `/api/pantry/link` (`id`,
`ingredient`). Existing add/qty endpoints remain. All writes are atomic.

Full-week shopping includes `buy_self`, `missing`, and `known_amount`; `amount`
and `buy` are null when a draft contributes unknown requirements for that ingredient.
The approved cart handoff excludes self-buy lines from `shopping_list.lunch` and
exposes them under `shopping_list.personal`. Partial draft plans are not exportable.
The legacy lunch generator also respects preferences and shares stock for the new
pantry format. Old fixture data without `staples` keeps historical reserved rules.

---

# Current full-week data (2026-09-09)

## `data/week.json`

Atomic source of truth for the repeating template, independent of calendar dates.
`schema_version: 1`, integer `revision`, `status: draft|approved`, `approved_at`,
`profile` (weight_kg, goal_kg, age, height_cm), provisional `target_kcal`, `recipes`,
and `days` (exactly seven arrays, Monday first).
Each day entry is `{slot, recipe_id, servings}`; servings is positive and may be fractional.
Slots are breakfast, lunch, dinner, snack, drink; multiple snacks/drinks are supported.
Recipes have `id`, Polish `name`, integer `yield`, `active_min`, `total_min`,
`steps`, `prep_note`, and `ingredients`. Each ingredient has its Polish name,
`grams` of the edible portion in the reference food's stated form, `food_id`
(the nutrition reference, NOT a shopping product ID), and a nullable verified `shop`.
`null` shop means not checked, NOT unavailable. No price is invented.

## `data/nutrition_foods.json`

Snapshot of selected USDA SR Legacy rows. Dataset URL and retrieval date are saved.
`foods` maps FDC IDs to name, exact English source description, `source_url`,
`nutrition_source: reference`, `nutrients` per 100 g and original `source_rows`.
Missing nutrients are null. Units and nutrient IDs are declared in `scripts/week.py`.
No IU/RAE or mg/µg conversion is implicit. Niacin is not presented as NE.
These are food-composition references, not a remembered shop-product mapping.

## Calculation and API

`GET /api/week` reads disk fresh and returns `document`, `summary`, `foods`, and
nutrient metadata. Each nutrient result carries `known` (unrounded known subtotal),
`missing` (number of missing contributions), `value` (null unless complete).
Recipe totals = sum(grams / 100 × reference) / yield × scheduled servings.
Weekly averages always divide by seven. Empty days and missing sources are incomplete;
a day missing a main meal is labelled as an incomplete schedule even if entered foods
have complete nutrient data. Totals describe planned intake, never actual consumption.

`POST /api/week/save` takes `{document}`. It validates the entire document and compares
revision under a lock before atomic replacement. Every edit returns to draft and
increments revision. `POST /api/week/approve` takes `{revision}`; it requires all main
meals and complete calorie data, then approves only that reviewed revision. No pantry
or legacy menu/plan writes occur. `--data-dir` on the server isolates API data for checks.

## Cart handoff

`python3 scripts/week.py --shopping` reads an approved template and prints a fresh
full-week shopping handoff. It writes nothing. It includes `week_revision`, current
`date`, and the legacy-compatible `shopping_list` envelope. The `lunch` key now covers
ALL meals; `pantry_topup` is empty. `shop: null` means search Frisco first, not unavailable.
Do not buy drinking water automatically when the user has tap water. Edible weights
must be converted to purchasable whole fruit/eggs with that conversion stated at fill.
Staged carts from this system carry `week_revision` and `shopping_snapshot` (the exact
handoff used); `for: lunch` is retained for compatible ingredient recording.
`bought_against` must exactly match the new ingredient name. Record-cart stays separate.
Legacy pending carts without week_revision still use the historical plan below.

---

# Historical lunch-only schemas

# Data schemas

The shape of every file under `data/`. `SPEC.md` says what we're building; this says how it is
stored. Written down because M1 criterion 8 requires the schema to be explicit rather than implied
by the data.

Conventions that apply everywhere: 2-space indent, UTF-8, `ensure_ascii=False`, atomic writes
(temp file then rename). IDs are lowercase kebab-case ASCII slugs. Display names are Polish.
**Ingredient names are the source recipe's own words** and are never normalised, translated or
slugified.

---

## `data/menu.json`

```jsonc
{
  "updated_at": "2026-07-27",     // ISO date, null before first write
  "dishes": [ /* Dish */ ]
}
```

### Dish

| Field | Type | Notes |
|---|---|---|
| `id` | string | kebab-case slug, unique, matches the photo filename |
| `name` | string | Polish display name |
| `cuisine` | string | Polish, free text (`meksykańska`, `indyjska`, …). Used by the planner's variety rule |
| `portions` | integer ≥ 1 | **Per dish.** No global value. Ingredient amounts are for exactly this many portions |
| `source` | string (URL) | Where the recipe came from |
| `source_note` | string \| null | Provenance when amounts did not all come from the source — which parts are the user's own |
| `photo` | string \| null | Repo-relative, `site/img/<id>.jpg` |
| `time` | object | `{ prep_min, cook_min, passive_min }`, integers. One cooking session; never divided per portion. `passive_min` is unattended time (marinating, chilling) |
| `rating` | integer \| null | 1–5. `null` means unrated and scores neutral in the planner |
| `components` | array | Ordered. See below |
| `steps` | array of string | Ordered method steps |
| `per_portion` | object | `{ kcal, protein_g, price_pln }`. Computed once at add-time and **frozen** |
| `flags` | array of string | e.g. `"ingredient_not_found"`. Empty array when clean |

### Component

Recipes are not flat. A chili has a spice blend you grind first, then the pot, then toppings; a
salmon plate has the fish, a salad and a dressing. Flattening loses which lines belong together.

```jsonc
{ "name": "Chili powder", "ingredients": [ /* Ingredient */ ] }
```

### Ingredient

| Field | Type | Notes |
|---|---|---|
| `name` | string | **The source recipe's own words.** Not the shop's product name |
| `amount` | number | As the recipe states it |
| `unit` | string | As the recipe states it: `tsp`, `Tbsp`, `g`, `ml`, `szt`, `ząbek`, `puszka` |
| `buy` | object \| null | `{ amount, unit }` in cart-actionable units — `g`, `ml` or `szt` only |
| `shop` | `"frisco"` \| `"kuchnie_swiata"` \| null | Frisco wins when both stock it. `null` only when flagged |
| `price_pln` | number \| null | Cost of **this amount**, not of the pack |
| `kcal` | number \| null | Calories in **this amount** |
| `protein_g` | number \| null | Protein in **this amount** |
| `nutrition_source` | `"frisco"` \| `"reference"` \| null | Where `kcal`/`protein_g` came from: the shop's own nutrition panel, or a standard food-composition reference when the shop publishes none |
| `product_priced_against` | string \| null | The exact product listing the price was scaled from, verbatim (brand, pack, zł/kg, price). The audit trail — it is how a reader confirms a number was looked up and not invented |
| `to_taste` | bool | Optional, omitted when false. Salt and pepper — no meaningful amount |
| `optional` | bool | Optional, omitted when false. Serving suggestions |
| `flagged` | bool | Optional, omitted when false. In neither shop |
| `note` | string \| null | Why a substitution or flag happened |

**Why `buy` exists.** The shopping list must carry quantities the cart can act on (`ml`/`g`/`szt`),
but recipes say `2 tsp` and `1 puszka`. That conversion is ingredient-specific — 2 tsp of cumin and
2 tsp of salt are different weights — so the planner cannot do it generically. It is worked out
once at add-time, when the price is being scaled off a pack anyway, and stored.

**Lines excluded from the totals:** any line with `to_taste`, `optional`, or `flagged` set.

The two kinds of exclusion carry different things, and the difference is not cosmetic:

- A **`flagged`** line is stocked by neither shop, so `shop`, `price_pln`, `kcal` and `protein_g`
  are all `null`. It must never carry a zero — zero claims something is free, `null` admits it is
  unknown.
- A **`to_taste`** or **`optional`** line *is* stocked and *is* bought: salt and an oil spray go in
  the cart like anything else. So it keeps its real `shop` and `price_pln`, and only its nutrition
  is `null` — either because no meaningful amount is used, or because the shop publishes none.

Both are excluded from `per_portion`. Keeping the price on a purchasable line is deliberate: the
shopping list has to ask for it, and cart-fill has to buy it. `checks/check_menu.py` enforces the
split.

**Ingredients that are not bought are not lines.** Tap water is the usual case. It is not an
ingredient line at all: the amount lives in the dish's `steps`, so a cook still sees it, and it
never reaches a shopping list. It is deliberately not `flagged` — flagged means both shops failed
to stock something wanted, which is a different claim and would clutter the flagged list the user
reviews.

**Totals.** `per_portion.<x>` = `sum(<x> over included lines) / portions`. Frozen at add-time,
never recomputed. `checks/check_menu.py` re-derives it and fails if it has drifted.

---

## `data/pantry.json`

```jsonc
{
  "updated_at": null,
  "items": [ /* PantryItem */ ]
}
```

| Field | Type | Notes |
|---|---|---|
| `id` | string | kebab-case slug, unique |
| `name` | string | **The real product bought** — actual brand and pack, not recipe language |
| `shop` | `"frisco"` \| `"kuchnie_swiata"` \| null | `null` for items bought in a physical shop |
| `pack_size` | number | The real pack size, read off the product |
| `pack_unit` | string | `g`, `ml`, `szt` |
| `qty` | integer | Number of whole packs. **No partial packs in v1** |
| `cel` | integer \| null | Weekly target. Set **only** for the breakfast/dinner set; `null` for cart-recorded items |
| `set` | `"sniadania"` \| null | `null` for cart-recorded items |
| `bought_against` | string \| null | The shopping-list **ingredient name** this product was bought against. Written by record-cart |
| `added_at` | string | ISO date |

Two fields carry the weight here. `cel` splits the pantry: items with a target are the reserved
breakfast/dinner set, topped up to `cel` every week and **never** drawn down by a lunch dish; items
without one were recorded from a cart and are only rebought when a plan needs them. `bought_against`
is the bridge from recipe language to a real product — it cannot be declared in advance because the
product is not known until the cart is filled, and it is what lets the next plan see "I already have
soy sauce" and lets cook-deduction find the right item.

---

## `data/plan.json` and `data/plans/<date>.json`

The same shape in both places. `data/plan.json` is the current week; `data/plans/<date>.json` is
that week kept for history, written at the same time. History drives recency scoring and answers
"what have I already made".

```jsonc
{
  "date": "2026-07-27",           // ISO. Also the history filename
  "dishes": [                     // exactly 3, in pick order
    { "id": "mapo-tofu", "name": "Mapo tofu z ryżem", "portions": 2,
      "cuisine": "chińska", "per_portion": { "kcal": 946, "protein_g": 44.9, "price_pln": 18.11 } }
  ],
  "lunches": 6,                   // sum of portions. 5 or 6; a 5 is a valid week
  "per_lunch": { "kcal": 953, "protein_g": 49.1 },
  "nutrition": {
    "kcal_band": [850, 1150],
    "kcal_ok": true,
    "protein_note": "reported, not gated"
  },
  "price_pln": 45.81,             // whole week, reference only. Never used to select
  "shopping_list": {
    "lunch": [ /* ListLine */ ],       // ingredient names + summed amounts
    "pantry_topup": [ /* TopUpLine */ ],  // breakfast/dinner set, in whole packs
    "covered": [ /* ListLine */ ],     // needed, already on hand, not bought
    "unavailable": [ /* ListLine */ ]  // in neither shop. Listed, never silently dropped
  },
  "generated_at": "2026-07-27"
}
```

### ListLine — a lunch ingredient to buy

| Field | Type | Notes |
|---|---|---|
| `name` | string | **The recipe's own words**, exactly as `menu.json` has them. Never a product name and never an ID |
| `amount` | number | Summed across the planned dishes. **No pack rounding** — that is cart-fill's job |
| `unit` | `"g"` \| `"ml"` \| `"szt"` | Cart-actionable. Comes from the ingredient's `buy.unit` |
| `shop` | `"frisco"` \| `"kuchnie_swiata"` \| null | `null` only on an `unavailable` line |
| `dishes` | array of string | Which planned dishes need it, by dish id. Dish ids, never product ids |
| `optional` | bool | Optional, omitted when false. From a `to_taste` or `optional` ingredient line |
| `had` | object \| null | On a reduced or covered line: `{ amount, from }` — how much the pantry supplied and which product |

### TopUpLine — a breakfast/dinner item below its target

| Field | Type | Notes |
|---|---|---|
| `name` | string | The **real product**, as `pantry.json` holds it |
| `packs` | integer | `cel - qty`. Whole packs, per spec rule 16 |
| `pack_size`, `pack_unit` | number, string | Restated so the list is readable without opening the pantry |
| `shop` | string \| null | |

**Why two sections rather than one list.** A lunch need is an amount of an ingredient (`120 g`
of an ingredient whose product is not yet chosen); a top-up is a count of a known product
(`2 packs` of a specific 450 g tub). Merging them would force one of the two into a unit it does
not have. Criterion 8's "top-up + full lunch need" is the sum of these two sections.

**The reserved set is never consulted by the lunch diff.** Only pantry items with `cel: null` can
reduce a lunch need, and the matching key is the item's `bought_against` — the recipe-language
ingredient name it was bought against. There is no ingredient registry, so that recorded link is
the only bridge from a recipe word to a real product.

---

## `data/cart_pending.json`

Written by `/fill-cart`, consumed by `/record-cart`, transient. It is the handover between "I put
these products in a cart" and "these products are now in my kitchen", and those are deliberately
two user-triggered steps that never chain.

```jsonc
{
  "staged_at": "2026-07-27",
  "plan_date": "2026-07-27",        // which plan's list this cart was filled from
  "items": [ /* StagedItem */ ],
  "unfilled": [ /* UnfilledLine */ ],
  "totals": { "frisco": 128.4, "kuchnie_swiata": 34.9 }
}
```

### StagedItem — one product actually in the cart

| Field | Type | Notes |
|---|---|---|
| `product` | string | The **real product name**, read off the shop, verbatim |
| `shop` | `"frisco"` \| `"kuchnie_swiata"` | |
| `pack_size`, `pack_unit` | number, string | The **real** pack, read off the product. Not a catalogue default |
| `qty` | integer | Packs in the cart |
| `price_pln` | number \| null | What the cart shows for this line |
| `for` | `"lunch"` \| `"topup"` | Which section of the list it came from |
| `bought_against` | string \| null | **The shopping-list ingredient name.** Set for `lunch` items; this is the link record-cart writes into the pantry, and the only bridge from a recipe word to a real product. Identifies a line together with `line_unit` — see below |
| `pantry_item_id` | string \| null | Set for `topup` items: the existing `pantry.json` row to increment, so a top-up never creates a duplicate row |
| `also_covers` | array \| null | Other list lines this same purchase satisfies, as `[{name, unit}]`. See below |
| `line_amount`, `line_unit` | number, string | What the list asked for. Kept so a reviewer can see pack ≥ need without reopening the plan |
| `note` | string \| null | Why a substitution or an odd pack choice happened |

**`also_covers` exists because one product can satisfy several list lines.** Chicken tikka needs
`lemon` twice — 60 ml of juice and 60 g of wedges — and a single bag of lemons covers both. Staging
it as two items would make record-cart add the packs to the pantry twice, so instead there is **one
staged item per actual purchase**, and the extra lines it satisfies are listed in `also_covers`.
Every line still traces back, and the pantry still receives what was really bought. Amount coverage
is checked against the sum of the primary line and everything in `also_covers`.

### UnfilledLine — a list line deliberately left unbought

| Field | Type | Notes |
|---|---|---|
| `name`, `amount`, `unit` | | Copied from the list line |
| `shop` | string \| null | Where it was looked for |
| `reason` | string | Why. An unfindable item is **reported, never silently substituted** |

**A list line is identified by `(name, unit)`, not by name alone.** One dish can hold the same
ingredient twice in different units, because names stay in the recipe's own words: chicken tikka
has `lemon` as `60 ml` of juice in the marinade and `60 g` of wedges to serve. Both are the same
lemon in the shop and both belong on the list. So `bought_against` alone is ambiguous, and it is
`bought_against` + `line_unit` that pins the line — the same pair the pantry diff already matches
on in `plan.py`.

**Every staged item traces back to a list line** — `bought_against` + `line_unit` for lunch items,
`pantry_item_id` for top-ups. That is criterion 2 of M6 and `checks/check_cart_pending.py`
asserts it mechanically: an item in the cart that matches no line on the plan's list is the
exact failure that happened last time, when filling was done from raw recipes instead of the list.

**`fill-cart` never writes `pantry.json`.** Only `record-cart` does, and only when the user runs it.

---

## `data/cooked.json`

What was made and when, and — critically — **exactly what each cook took out of the pantry**.

```jsonc
{
  "updated_at": "2026-07-27",
  "events": [ /* CookEvent */ ]
}
```

| Field | Type | Notes |
|---|---|---|
| `id` | string | `<date>-<dish_id>-<n>`, unique. `n` disambiguates cooking the same dish twice in a day |
| `dish_id`, `dish_name` | string | |
| `date` | string | ISO date cooked |
| `portions` | integer | The dish's own portion count, as stored |
| `plan_date` | string \| null | Which plan it came from, when it came from one |
| `deductions` | array | `[{pantry_item_id, product, for_ingredient, packs}]` — **the actual deltas applied** |
| `shortfalls` | array | `[{ingredient, amount, unit, reason}]` — needed but not in the pantry. Reported, never silently zeroed |
| `pantry_updated_at_before` | string \| null | `pantry.json`'s `updated_at` before this cook |

**Undo replays `deductions` in reverse and restores `pantry_updated_at_before`.** It does not
recompute anything. Recomputing would drift the moment a pack size or a link changed between the
cook and the undo, and the requirement is that undo returns `pantry.json` to its *exact* prior
state — so the deltas are stored rather than derived.

**How much is deducted: the nearest whole pack**, `round(need / pack_size)`, half up. 282 g of a
400 g pack of beef deducts 1; 1 g of a 15 g jar of coriander seed deducts 0. v1 does not model half
a jar (spec rule 16), so some rounding is unavoidable, and nearest is the only choice that lets meat
and tins deplete while spice jars persist. Rounding down never depletes anything; rounding up makes
every plan re-buy every spice every week.

**Cook deduction respects the reserved set.** Only pantry items with `cel: null` are ever drawn
down, the same rule the plan's diff follows — a lunch may not eat the breakfast eggs (spec rule 14).
Matching is on `bought_against` + `pack_unit`, the same pair used everywhere else.
