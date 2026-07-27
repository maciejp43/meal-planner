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

**Lines excluded from the totals:** any line with `to_taste`, `optional`, or `flagged` set. Those
carry `null` for price and nutrition. A flagged line must never carry a zero — zero is a claim that
something is free, `null` is an admission that it is unknown.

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

## `data/plans/<date>.json` and `data/cart_pending.json`

Defined at M5 and M6 respectively. Not yet designed — adding them here before the planner exists
would be guessing.
