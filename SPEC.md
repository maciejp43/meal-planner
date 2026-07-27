# Meal Planner — Spec

Personal lunch planner, rebuilt from scratch. Local-first: plain JSON files on disk are the single
source of truth, a small local web app reads and writes them, and Claude Code operates on the same
files.

Status: kickoff, 2026-07-26. Nothing built yet — the previous build's files were deleted from the
working tree deliberately (recoverable at commit `65cf5f1` if ever needed, but we are not reusing
them).

---

## Goal

Remove the weekly "what do I eat and what do I buy" decision, without losing control of it.

The real output is a **decision + a cart**: three dishes chosen for the coming 6 days, and a
shopping list concrete enough that the cart can be filled and checked out in one sitting. The
nutrition gate (~1000 kcal / ~50 g protein per lunch) is what makes the decision automatable —
otherwise the choice would need thinking every week.

Secondary goal: the data is mine. Every dish, price, calorie count and pantry item lives in a JSON
file I can read, edit by hand, and diff in git.

---

## Users

One person: me. 20yo male, 185 cm, 80 kg, trains 3–4×/week, maintaining weight.

- TDEE roughly 2700–2800 kcal; ~150–160 g protein/day. Never properly verified.
- **Lunch target ≈ 1000 kcal and ~50 g protein.** Breakfast and dinner are flexible and out of
  scope for now.
- Cooks ~2 portions at a time, eaten across 2 days, not necessarily cooked in one session.
- Buys from the **medium quality/health shelf** on Frisco — not premium, not bottom.

**No taste preferences are recorded anywhere in this project** — no liked or disliked ingredients,
cuisines or proteins, in the data, the skills or these docs. I say what I want when I ask for it,
and anything already in the menu is there because I chose it. Nothing filters dishes on taste.

No multi-user support, no accounts, no sharing in v1.

---

## Scope

### In (v1)

**Menu**
- A menu of lunch dishes in `data/menu.json`. Per dish: ingredient list, step-by-step recipe,
  recipe source link, photo, prep/cook time, personal rating, per-portion kcal and protein,
  per-portion price.
- **Each dish declares its own portion count**, as a per-dish field. Most are 2; some dishes only
  make sense at 1 (e.g. a single salmon fillet). There is no global portions value.
- Prep/cook time is one cooking session and is never divided per portion.
- Ingredient names are written **as the original recipe writes them**, not as shop product names.
  This is deliberate: it leaves the cart-fill step free to pick the most suitable concrete product
  at buy time instead of being locked to one chosen months earlier.
- **Per-ingredient price and calories, scaled to the recipe amount.** 2 tbsp of olive oil shows the
  cost and kcal of 2 tbsp, never of the bottle. Dish per-portion price and nutrition are the sum of
  its ingredient lines divided by 2. Both are **computed once, when the dish is added to the menu**,
  and then frozen on the dish. Nothing recomputes them.
- Each ingredient is tagged with the shop that has it. **Frisco takes priority** — if an item is in
  both Frisco and Kuchnie Świata it is tagged `frisco`. Ingredients found in neither are flagged
  explicitly on the dish.
- Menu seeded with **3 recipes I will provide**. It grows only through the recipe-finder skill.

**Adding a dish (`/add-dish` skill)**
- Given a recipe — a URL or pasted text — it does the shop lookup for **every ingredient the dish
  needs**, computes price and calories scaled to the recipe amount, tags each ingredient's shop with
  Frisco priority, flags anything found in neither shop, scales the recipe to the dish's declared
  portion count, and writes a complete dish into `menu.json`.
- This is the only place a dish enters the menu, and it does so **only on my approval**.
- The lookup is Claude driving my browser, not an API. The skill is a written procedure, and it is
  extracted from doing the work by hand first — not guessed at in advance.

**Finding recipes (`/find-recipe` skill)**
- I say what I want ("find me Thai chicken dishes"). It searches and returns a short candidate list:
  source link, prep time, ingredient overview, and whatever nutrition the source page itself states,
  clearly marked as unverified.
- **No price or calorie work happens at the candidate stage.** No shop lookups. That is `/add-dish`'s
  job, and it happens only for a candidate I approve.
- **It only proposes. I decide.** Nothing enters `menu.json` except through `/add-dish`.

**Weekly plan**
- Picks **exactly 3 dishes** for the week. Lunches = the sum of those dishes' portions, so a week is
  **5 or 6 lunches** depending on whether a 1-portion dish got picked. A 5-lunch week is accepted —
  I sort the sixth day out myself. The plan states the lunch count plainly so I'm never surprised.
- Nutrition is judged **per lunch**: the average over portions, not over dishes. A 1-portion dish
  weighs half as much in that average as a 2-portion one.
- **One shopping trip per week** covers all three dishes. The plan may mark fresh items that should
  go to the freezer on arrival.
- Selection optimises nutrition (average kcal/protein near target) and variety (cuisine, protein
  type, recency against past plans). **Price is never a selection filter** — pruning by cost is a
  manual decision I make later.
- I can swap any of the three dishes and the plan recomputes.
- Plan history is kept per date so recency scoring and "what have I already made" both work.

**Shopping list**
- The plan diffs its ingredient needs against the pantry and emits a list of
  **product NAMES + quantities + shop** — deliberately **not** product IDs.
- Choosing the concrete product is the cart-fill step's job, not the plan's.

**Cart fill (skill, separate step)**
- Claude drives my already-logged-in Chrome (login + delivery postcode already set), searches each
  name, picks a concrete product, adds it, and **stops before checkout**. Never buys.
- Prefers larger value packs for long-life staples (soy sauce, oil, rice, vinegar, pastes).
  Large packs are fine; leftovers go to the freezer where relevant.
- Fills the Frisco cart first, then Kuchnie Świata for what only they have.
- Stages what it added into a pending file. Does **not** touch the pantry.

**Record cart (skill, separate, user-triggered)**
- A third step, run only when I say so, commits the staged cart into the pantry with the **actual**
  product name, real pack size and quantity bought. The pantry holds real products, not
  recipe-language names.
- Each recorded item also stores **which shopping-list ingredient it was bought against**. That
  link is created by the cart, not declared in advance, and it is what lets the next plan know
  "I already have soy sauce" and what lets cooking deduct from the right item.
- Must never run automatically after cart fill.

**Pantry**
- Holds the **breakfast/dinner set** (each item with a target `cel`, topped up to target every
  week) **plus** lunch and durable items recorded from carts (no target — rebought only when a plan
  needs them and stock is short).
- The breakfast set is **reserved**: a lunch dish needing eggs does not draw down breakfast eggs.
  Weekly list = top-up to `cel` + full lunch need.
- Editable in the web app. Every edit lands in `data/pantry.json` immediately.

**Cooking**
- Marking a dish cooked deducts its ingredients, in the amounts stored on the dish, from the pantry
  in whole units.
  **No partial-pack tracking in v1** — half a jar is not modelled. Possibly later, not a priority.
- I can see what I have already made and when.

**Web app (local)**
- Pages: menu (browse dishes, full recipe + photo), pantry (editable), plan (view, swap, mark
  cooked), cooking history.
- Runs at localhost against a small local server. **Anything I click writes to the JSON files
  immediately**, so Claude sees the result on its next read. The site holds no state of its own.

### Out (v1)

- **Full calorie tracking.** Deferred to a later phase and will be designed then. v1 only carries
  per-dish kcal/protein and uses them as the lunch selection gate. No daily logging, no
  breakfast/dinner totals.
- Hosting / deployment / accounts / auth. Local-only. Multi-user comes with hosting, if ever.
- Automated checkout or stored payment. The cart is always handed to me to finish.
- A remembered ingredient → concrete product map. The cart-fill skill re-decides each time.
- Shops beyond Frisco and Kuchnie Świata.
- Dinner and breakfast planning as dishes.
- Mobile/phone access.

---

## Requirements & Constraints

**Hard**
1. JSON files on disk are the only source of truth. No database, no hosted store, no state that
   lives only in the browser.
2. Site → Claude visibility: a click in the web app must be visible to Claude on its next file
   read, with no export or sync step in between.
3. The three shopping steps — **plan → cart fill → record cart** — are separate and never chained
   automatically. Each is triggered by me.
4. Cart fill always stops before checkout.
5. Shopping list carries names and quantities, never product IDs.
6. Each dish declares its own portion count; cook time is one session. No global portions value.
7. Frisco takes priority over Kuchnie Świata for any ingredient both stock.
8. Nothing is added to the menu without my explicit approval.
9. Price is never used to filter dish selection.

**Stack**
- Python for the CLI logic (planning, shopping list, pantry math), plain HTML + vanilla JS for the
  pages, a small Python local server exposing read/write endpoints over the JSON files.
- No build step, no framework, no npm dependency tree.
- Browser automation via the gstack `/browse` skill attached to my real Chrome. Never
  `mcp__claude-in-chrome__*`.

**Environment**
- macOS. Frisco (`frisco.pl`) needs login **and a delivery postcode** or the cart silently stays
  empty. Kuchnie Świata (`sklep.kuchnieswiata.com.pl`, IdoSell) has no such requirement.
- Frisco search results put ads on top; match by name and reject wrong product forms.

---

## Open Decisions

### Settled

- **Ingredient names stay in recipe language, always.** No slug layer, no canonical registry. The
  bridge from recipe language to real products is built by the cart at record time (see
  *Record cart*), because that is the only moment a real product is known.
- **Nutrition and price are per dish, computed at menu-add time and frozen.** No per-ingredient
  nutrition table, no recomputation, no automatic re-pricing.
- **Prices are a reference only.** They will go stale and that is accepted. Exact finance tracking
  is a later feature and is parked.
- **An ingredient in neither shop does not block the dish.** It is added with the ingredient flagged
  and unpriced. I decide about substitutes when I look at the dish.
- **Cooking is tracked per dish, not per day.** The 3 dishes are not pinned to fixed days — I cook
  when I feel like it and mark that dish cooked. Matches how I actually cook.
- **Rating is optional.** Unrated dishes score neutral so new dishes still get picked.
- **Shopping-list quantities** carry the summed recipe amount in a unit the cart can act on
  (ml / g / pieces). All pack-size rounding lives inside cart-fill, never in the plan.
- **Price and calorie lookup happens only at menu-add time**, and covers every ingredient in the
  dish. The recipe-finder does no shop lookups.
- **No partial packs.** Pantry quantities are whole units. Deferred, low priority.
- **Portions are per dish, not global** (2026-07-26, discovered entering the seed dishes). Most
  dishes are 2 portions; a salmon fillet is 1.
- **Dishes are sized to the lunch target** (2026-07-27). A recipe whose portion lands far above
  ~1000 kcal gets its **amounts trimmed** at add-time until it does. The target is not moved to fit
  the recipes, and portions are not re-split to hide the size.
  **Trim fat and starch before protein** — oil, rice, cheese, cream — because the ~50 g protein
  floor has to survive the cut. Trimming proportionally would drop protein below it.
  The trimmed amounts are what goes in the menu; price and calories are scaled with them.
- **The planner picks exactly 3 dishes, and a week is 5 or 6 lunches.** Dish count is the fixed
  thing, not lunch count — it keeps cooking sessions and shopping predictable. A 1-portion dish
  costs a lunch and that's accepted; the plan says so explicitly.

### Still open

Nothing blocking. Two things to revisit later, both explicitly parked: exact finance tracking, and
full-day calorie tracking.

---

## Milestones

Each milestone ends in something I can run and check. Nothing starts until the previous one is
accepted.

**M1 — Data model + the 3 seed dishes**
Schema for `menu.json` and `pantry.json`. My 3 recipes entered by hand, fully priced and
calorie-counted per ingredient, shop-tagged, unfound items flagged. Deliverable: I can read the JSON
and it's obviously correct.
*Depends on: me handing over the 3 recipes.*

**M2 — `/add-dish` skill**
Extracted from M1, once the work has been done by hand three times. Takes a recipe URL or pasted
text and produces a complete, priced, calorie-counted dish in `menu.json` on my approval. Everything
learned about shop search during M1 — ad tiles, wrong product forms, missing items — is written down
here. Deliverable: a 4th dish added by the skill passes M1's check unchanged.
*Sequenced here because being able to add dishes 4–15 is worth more than a page showing three.*

**M3 — Menu web page**
Browse the menu, open a dish, see photo, ingredient table with amounts + per-amount price and kcal,
full recipe steps, prep time, per-portion kcal/protein/price. Read-only.

**M4 — Pantry**
`pantry.json` seeded with the breakfast/dinner set and targets. Editable pantry page: change
quantities, add and remove items, all writing straight to disk. Local server with read/write
endpoints.

**M5 — Weekly planner**
Pick 3 dishes for 6 days under the nutrition gate and variety rules. Diff against the pantry
(breakfast set reserved). Emit the shopping list as names + quantities + shop. Plan page with swap.
Plan history per date.

**M6 — Cart fill skill**
Drive my logged-in Chrome, fill the Frisco cart from the plan's list, then Kuchnie Świata, stop
before checkout, stage what was added. Verified against a real cart.

**M7 — Record cart + cook/deduct**
User-triggered skill commits the staged cart into the pantry with real products and pack sizes.
Marking a dish cooked deducts the dish's stored amounts in whole units, and undo restores them
exactly. Cooking history view.

**M8 — `/find-recipe` skill** — ✅ **built 2026-07-27, out of order**
Search for candidates by cuisine or craving and present them with source-stated information only. On
my approval, hand the chosen one to `/add-dish`. Built early because it touches no shared files and
could run in parallel with M1. Lives at `.claude/skills/find-recipe/SKILL.md`. Still unverified
against VERIFIER's M8 criteria — that needs a real search run.

**Later (not v1)** — calorie tracking beyond lunch, hosting, price refresh.
