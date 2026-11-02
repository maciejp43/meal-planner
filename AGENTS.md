# Current scope (2026-09-09)

The user has superseded lunch-only planning with one repeating seven-day full-food
menu, targeting a gradual change from 80 to 85 kg. Read the current sections at the
start of SPEC.md and VERIFIER.md first. `scripts/week.py`, `data/week.json`,
`data/nutrition_foods.json` and `site/plan.html` are the new system. It calculates
planned intake only. `menu.json`, `plan.json` and `site/lunch-archive.html` remain
legacy records/tools, not the active weekly schedule. Do not automatically regenerate
them or import old dishes. The rules below apply to legacy data where they conflict.

New menu drafts require explicit approval in the app (or a user instruction naming
the approved menu); creating the application does not approve its proposed dishes.
Nutrition references are snapshotted per 100 g with source rows; recipe and schedule
edits recompute totals. Unknown is never zero. Portion sizes may be fractional;
pantry packs remain whole units. The new shopping list includes all food and never
adds the old breakfast target top-ups separately.

---

# Meal Planner

Personal lunch planner for one person. Picks 3 dishes for a 6-day week (5 or 6 lunches, since each
dish declares its own portion count), diffs them against the pantry, and emits a shopping list
concrete enough to fill a cart in one sitting. Local-first: plain JSON files on disk are the single source of truth, a small local
web app reads and writes them, and Codex operates on the same files.

Rebuilt from scratch starting 2026-07-26. The previous build is gone from the tree (available at
commit `65cf5f1`); **do not restore or copy from it** — its schema decisions were superseded.

---

## Where things live

| Path | What |
|---|---|
| `SPEC.md` | **What we're building and why.** Scope, hard requirements, settled decisions. Read before proposing anything. |
| `VERIFIER.md` | **What "done" means.** Per-milestone acceptance criteria, how each is checked, and what fails a milestone. |
| `data/menu.json` | Dishes: ingredients, recipe steps, per-portion kcal/protein/price. |
| `data/pantry.json` | What's at home. Breakfast/dinner set (with targets) + items recorded from carts (no targets). |
| `data/plan.json` | Current week's plan + shopping list. |
| `data/plans/<date>.json` | Plan history. Drives recency scoring and "what have I already made". |
| `data/cart_pending.json` | Staged cart contents, written by cart-fill, consumed by record-cart. Transient. |
| `scripts/` | Python CLI logic: planning, shopping list, pantry math. |
| `site/` | Pages (`menu.html`, `pantry.html`, `plan.html`) + shared JS. No build step. |
| `site/img/<id>.jpg` | Dish photos. |
| `checks/` | Verification scripts. `python3 checks/run.py` runs all of them. |
| `.Codex/skills/` | Project skills: `add-dish` (M2), `fill-cart`, `record-cart`, `find-recipe` (M8). |

Working notes and throwaway scripts go in the session scratchpad, never in the repo.

---

## Stack & conventions

- **Python 3** (`python3`, system install) for all logic. Standard library only — no pip
  dependencies.
- **Plain HTML + vanilla JS** for pages. No framework, no build step, no npm.
- **A small local Python server** exposes read/write endpoints over the JSON files. Start it, open
  `localhost`, and everything works. It is the only way the pages write.
- **Browser automation** via the gstack `/browse` skill, attached to the user's real Chrome (already
  logged in, postcode set). Never `mcp__claude-in-chrome__*`.
- JSON: 2-space indent, UTF-8, `ensure_ascii=False` — Polish text stays readable and diffs stay
  reviewable.
- Dish and ingredient IDs: lowercase kebab-case ASCII slugs. **Display names are Polish** and are
  never normalised.
- User-facing text (pages, plan output, shopping lists) is **Polish**. Code, comments and these
  docs are English.
- Writes to any `data/*.json` are **atomic**: write a temp file, then rename over the target. A
  killed process must never leave a truncated file.

---

## Rules

1. **JSON files on disk are the only source of truth.** No database, no hosted store, no state that
   lives only in the browser. A click in the web app must be visible to Codex on its next file
   read, with no export or sync step.
2. **The three shopping steps are separate and never chained.** plan → cart fill → record cart. Each
   is triggered by the user, explicitly. Cart-fill must never write to `pantry.json`.
3. **Cart fill always stops before checkout.** Never buy anything.
4. **The shopping list carries names + quantities + shop. Never product IDs.** Choosing the concrete
   product is cart-fill's job, at buy time.
5. **Ingredient names in `menu.json` stay exactly as the source recipe writes them.** Do not
   normalise, translate into shop language, or slugify them. This is deliberate — it leaves cart-fill
   free to pick the best product later.
6. **The pantry holds real bought products** (actual name, real pack size, quantity), plus the
   shopping-list ingredient each was bought against. That recorded link is what the plan's diff and
   the cook deduction use. There is no canonical ingredient registry.
7. **Each dish declares its own `portions`** (integer ≥ 1) and its ingredient amounts match it. Most
   dishes are 2; some are 1. There is no global portions value. Prep/cook time is one cooking session
   and is never divided per portion.
8. **A week is exactly 3 dishes and therefore 5 or 6 lunches.** Dish count is fixed, lunch count is
   not. Nutrition averages are **per lunch, weighted by portions** — never a mean across dishes.
9. **Size dishes to the lunch target.** A portion lands near ~1000 kcal. Protein around ~50 g is a
   **guideline, not a floor** — more or less is fine, and a dish is never rejected for missing it.
   If a source recipe is far above the kcal target, trim its amounts; prefer cutting fat and starch
   (oil, rice, cheese, cream) before protein, but a proportional trim is acceptable when asked for.
   Never move the kcal target to fit a recipe, and never re-split portions to disguise the size.
10. **Nothing enters `menu.json` without the user's explicit approval.**
11. **Price and calorie lookup happens once, when a dish is added**, covering every ingredient,
    scaled to the recipe amount (2 tbsp of oil, not the bottle). Frozen afterwards. Never recomputed.
    Prices are a reference only.
12. **Frisco takes priority over Kuchnie Świata** for any ingredient both carry. Ingredients in
    neither shop are flagged and left unpriced — they do not block the dish.
13. **Price never influences dish selection.** Pruning by cost is a manual decision the user makes
    later.
14. **The breakfast/dinner set is reserved.** A lunch ingredient never draws it down. Weekly list =
    top-up to target + full lunch need.
15. **Never invent a number.** A **price** always comes from a shop listing. **Nutrition** comes from
    the shop's panel where it exists, and from a standard food-composition reference where it does
    not — Frisco publishes none for much of its range. A reference figure must be labelled
    `nutrition_source: "reference"` and its dish flagged `nutrition_estimated`; guessing is never
    allowed, and neither is passing a reference figure off as the shop's. An unfound ingredient gets
    a flag, not a zero. A shop's own `0.00` placeholder is an absence, not a zero.
16. **Whole units only.** No partial-pack tracking in v1.

---

## Pre-existing skills — reconcile at M6/M7

`.Codex/skills/fill-cart` and `.Codex/skills/record-cart` **predate the rebuild** and survived the
tree clear. Keep their **operational notes** — Frisco's sponsored tiles at the top of search, the
`.cart-button_add` / `.cart-button_inputs` selectors, guest carts silently failing without a
postcode, `browse connect` to attach to the user's real Chrome, KŚ's cart living at `basketedit.php`
and registering a late add. Those are empirically earned facts about the shops and are still true.

Their **schema assumptions are superseded** and must be fixed before either skill is trusted:

| In the skill | Now |
|---|---|
| 4 portions per dish (2 people × 2) | **1 person, portions declared per dish** (usually 2, sometimes 1) — 3 dishes = 5 or 6 lunches |
| `data/pantry_pending.json` | `data/cart_pending.json` |
| Maps products to a `ref` in `data/ingredients.json` | **No registry exists.** The link is the shopping-list ingredient name the product was bought against |
| Tracks `used` for partial packs | **No partial packs.** Whole units only |

They also reference `scripts/plan.py` and `scripts/serve.py`, which don't exist yet.

## Working on this

- One milestone at a time, in `SPEC.md` order (M1 → M8). Finish and verify against `VERIFIER.md`
  before starting the next.
- After changing logic, run `python3 checks/run.py`. Report failures with their output; never
  describe a milestone as done on unverified code.
- New checks are derived from `VERIFIER.md`'s criteria, **not** from the code that was just written.
  Tests written against fresh code assert its bugs as correct behaviour.
- Parked for later, do not build: full-day calorie tracking, exact finance tracking, hosting/auth,
  partial packs, a remembered ingredient→product map.
