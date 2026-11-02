# Instinct integration (2026-11-02)

Approved scope: authenticated agent API with separate meal index/details, arbitrary
 dated plans (four days is a suggestion only), read-only shopping preview, actual
receipt recording, exact ingredient consumption, leftovers, pending orders, stock
correction and safe undo. Keep the repeating week as reference, not a required plan
shape. Preserve existing data and UI. Agent instructions are versioned and fetched
first on every task; unresolved questions go to the user, never guessed.

Use a revocable owner-created bearer key scoped to agent routes. Store only its hash;
show the value once to its owner. Browser Google authentication remains supported.
Every mutation needs instruction version, state version and a unique request ID.
Commit the request result, audit event and stock changes in one transaction; replay
identical requests, reject reused IDs with different bodies, stale state and outdated
instructions. No mutation from shopping previews. User-confirmed ingredient amounts and recipe
yield can be stored per plan entry (or supplied for ad-hoc cooking), so answers to
missing-quantity questions are reusable without editing base recipes. Unconfirmed
quantity overrides are rejected; completed entries cannot change their amounts. Missing nutrition never blocks
shopping. Unknown amounts, unresolved alternatives and incompatible units are explicit
blockers per ingredient. Keep personal-shopping requirements separate.

Pantry products retain whole-pack purchase metadata and track remaining amount in
pack units after partial use. Round purchases, not consumption. Legacy UI must display
remaining stock and preserve it on unrelated edits. Cooking any recipe deducts the
requested number of servings atomically or returns all shortages without deductions.
Do not invent conversions between g, ml, pieces or ingredient forms. Explicit receipt
links and permitted recipe alternatives determine equivalence. Record only received
items as stock; pending orders offset future shopping but are not food on hand.

Acceptance: isolated HTTP happy path context -> recipes -> flexible plan -> preview
-> pending order -> receipt -> cook -> eat leftovers -> undo/correction -> reload.
Test retries/concurrent duplicate submissions, different-body ID conflicts, expired
instruction versions, stale writes, revocation, unauthenticated requests, cross-origin
writes, token scope, rollback, missing quantities, choices, units, targets, Kup routing,
partial packs, mixed sizes, recipe yields, leftovers and preserved legacy behavior.
Inspect hosted UI and read-only live API. Do not test stock changes on real inventory.

---

# Simplified repeating meals (2026-11-02)

Supersedes the seven distinct meals per tab. Breakfasts: eggs once (5 eggs), chicken
wrap twice, hummus sandwiches twice, oatmeal with nuts and banana twice. Dinners:
skyr with nuts and frozen fruit three times, hummus sandwiches twice, chicken wrap
twice. Keep the existing extras in wraps, sandwiches and oatmeal. Shake daily:
30 g weighed peanut butter (approved fixed portion), 1/3 litre kefir, about 100 g
frozen fruit chosen from strawberries, blueberries or raspberries. Preserve lunches.

Keep unfinished recipes as drafts. Store and display supplied quantities and estimate
labels; never infer missing nutrition or portions. Draft shopping can use explicit
amounts in g/ml/szt; unresolved fruit choices must remain incomplete, never require
100 g of every alternative or bypass an alternative's purchasing preference.
Editing an unchanged ingredient in a draft must preserve its quantity metadata.

Trim visible fixed pantry definitions to retained ingredients and the three frozen
fruit options. Preserve actual product counts, purchasing choices, aliases and existing
explicit minimums; no invented stock or targets. Removed fixed definitions become
unlisted, so any real stock remains visible as temporary stock. Keep photo badges.

Acceptance: assert weekly frequencies, supplied quantities/estimate labels, preserved
lunch entries, real pantry products/preferences/minimums, and all retained photo paths.
Verify partial draft quantities, unknown nutrition and unresolved alternatives, and
save/reload without losing quantities. Inspect the live menu, shake details and pantry.

---

# Remembered sign-in and login-loop fix (2026-11-02)

A successful Google sign-in must remain authenticated on the next request and after
closing/reopening the browser. Accept equivalent combined or repeated Cookie headers.
Unrelated cookies, including Google’s unquoted JSON g_state, must not invalidate the
planner’s signed session. Conflicting duplicate authentication cookies fail closed.
Issue one persistent session cookie on sign-in, with Secure, HttpOnly, SameSite=Lax,
Path=/, Max-Age and Expires. Keep the owner signed in for 90 days since the last visit;
authenticated session checks renew that period. Anonymous/invalid sessions never renew.
The short-lived login nonce expires independently. Confirm session persistence before
leaving the login page; if persistence fails, show a recoverable error without bouncing
between pages. Temporary API errors must not be treated as a signed-out session.
Verify repeated-cookie headers, browser cookie-jar save/reopen, renewal near expiry,
expiration, logout, and frontend navigation only after confirmed authentication.

---

# Hosted private planner (2026-11-02)

User requested GitHub backup and Vercel hosting usable across devices, private to one
Google account. This supersedes local-files-only and parked hosting/auth constraints.
Local mode remains supported. Hosted mode stores the JSON documents together in Neon
Postgres with transactional writes; deployed JSON files seed it once and never reset
live data on cold start or redeploy. Multi-document actions commit or roll back together.
Only the configured verified Google email may obtain an authenticated session. Protect
all data reads, exports and writes; public static assets and login page contain no
personal JSON. Google client ID, owner email, database URL and signing secret are server
configuration, never committed credentials. Production must fail closed while sign-in
is not configured. Use free Vercel Hobby and the installed Neon Free integration.

---

# Category pantry and minimum stock (2026-11-02)

Pantry groups rows by editable food category. Each ingredient carries a small
Stałe/Obiad indicator instead of separate permanent/lunch sections. Fixed ingredients
have an optional minimum in g, ml or szt, editable in ingredient settings; unconfigured
values remain unset. Preserve existing explicit product targets by converting their
real pack sizes, but never invent other minimums. Aggregate only matching units.
A shortage appears immediately below the minimum. Kup=true routes replenishment online;
Kup=false keeps it visible on the personal shopping list. With known weekly need, buy
max(weekly requirement, minimum) minus stock, never add two duplicate top-ups. Unknown
recipe quantities remain unknown while the known minimum shortage is exposed separately.

Verify persistence/reload, category and fixed/temporary changes, shortages below/at/above
minimum, multiple pack sizes, incompatible units, purchasing routing, no duplicate
weekly top-up and unknown requirements. Inspect desktop/mobile grouping and controls.

---

# Pantry removal and bread consolidation (2026-11-02)

Users may remove an entire pantry ingredient, including empty permanent rows.
The row action “Usuń” opens a focused confirmation naming the ingredient and the
number of recorded packs it removes. Removing pantry stock does not remove recipe
requirements or turn off shopping; explain that in the confirmation. Remove all
linked product records atomically and stop keeping that ingredient permanently
visible. Preserve purchasing preferences and explicit aliases: retain its staple
metadata with listed=false. A later real purchase may appear again as other stock.
Cancel and failed requests leave data unchanged. Keep compact rows and filters.

Consolidate Chleb żytni, Pieczywo, Pieczywo pełnoziarniste and Pieczywo tostowe into
one permanent Chleb pełnoziarnisty row, retaining all old names as explicit aliases.
Update draft recipe bread ingredient names (and the rye-bread dinner title) to match.
Preserve real products, quantities, other preferences and original lunch recipes.

---

# Photo menu (2026-11-02)

Recipe browsing uses photo cards: three columns on desktop, two on phones.
Retain original lunch photos. Generate illustrative photos for the 21 draft meals,
with a small visible Polish “Poglądowe” badge on every illustrative image and a tooltip
explaining replacement with the eventual recipe photo. Store the asset path and
illustrative flag by recipe ID in data/recipe_photos.json, separate from recipe status.
Replacing a photo and setting illustrative=false removes the badge. Keep full recipe
names, meal-type tabs, draft status and existing detail navigation.

---

# Daily usability refinement (2026-11-01)

Optimize as a compact operational app. Pantry uses aligned rows, direct numeric
whole-pack edits, persistent search/filter controls, and focused add/edit dialogs.
Do not change stock units or invent pack sizes. Existing products support corrections
of name, linked ingredient, pack size, unit, shop and count in one atomic write.
A first stock entry needs a real product/pack; empty staple definitions are not stock.
Keep Kup semantics (checked = may buy online), both pantry sections and existing data.
Avoid full-page disabling or dropping edits during saves. Keep the user's place.
Reduce introductory chrome in the plan and recipe library. Explain incomplete draft
status and prevent a dead-end approval action. Keep meals first on mobile.

---

# Current scope — meal library and pantry ownership (2026-11-01)

The user approved the names/ingredient concepts of seven breakfasts, seven shakes
and seven dinners, as drafts only: quantities and recipes will be supplied later.
No invented weights, pack sizes, nutrition, prices or stock. Draft meals appear in
the repeating week, but unknown nutrition/requirements remain incomplete.
Keep the original six lunch recipes in menu.json and the saved plan.json selection.
Discard the unrequested September replacement recipes from the active week. Keep
five saved lunch portions, leaving two days unfilled, rather than inventing lunches.
Recipes has four tabs: breakfast, shake, lunch, dinner. Original lunch details remain
available and their saved nutrition is reused without recomputing reference values.

Pantry has persistent staple ingredient rows for breakfast/shake/dinner, and other
lunch stock. A shared ingredient belongs only to staples. Real products remain in
items with real pack sizes and whole-pack counts. Staple definitions and explicit
name aliases live in pantry.json; they are not fabricated product stock. Zero lunch
stock is hidden (retained on disk for undo), while staple rows remain at zero.
The pantry checkbox "Kup" defaults to checked (online buying allowed). Unchecking
it means "I buy it myself". Internally a persistent buy_self preference per ingredient
excludes it from online cart handoffs
and shows it on a separate personal-shopping list. It applies to shared ingredients,
all products linked to them, and survives depletion/replenishment. No fuzzy matching.
Unlinked products can be explicitly assigned to an ingredient in the pantry UI.
Changing ownership invalidates an existing cart snapshot. Cart fill and recording
remain separately triggered; this feature never fills a cart or places an order.

---

# Current scope — repeating full-day planner (2026-09-09)

This section supersedes the lunch-only rules below. The earlier specification remains
as documentation for the preserved lunch archive and its cart/cooking tools.

## Confirmed intent

One person, male, 20, 185 cm, 80 kg; goal 85 kg; trains 3–4 times/week.
No dietary restrictions. One fixed Monday–Sunday menu repeats until edited.
Include breakfast, lunch, dinner, snacks and drinks. Prioritize quick preparation
and batch cooking. Calculate the planned food only; no actual-intake journal,
weight journal, automatic weekly generation or calorie calibration algorithm.
The initial energy target is provisional and editable, calibrated through use.

## R1 — Full-week model and calculations

A separate atomic `data/week.json` contains seven day schedules, recipe definitions,
profile, provisional targets, approval status and a revision number. Nutrition is
computed from sourced per-100-g food composition snapshots and edible ingredient
weights, divided by the recipe yield, multiplied by scheduled portions. There is
no global 1000-kcal lunch gate. All 7 days count in weekly averages.
Unknown nutrient values propagate as incomplete; known subtotals are visible but
must never masquerade as complete totals or a nutrient deficiency diagnosis.
Reference composition is labelled estimated and linked to its exact record.
Generic label daily values, when shown, are distinguished from personal goals.

## R2 — Usable local planner

The plan page is the new entry point: seven days, recipes and batch yields, editable
meal assignments/portions and energy target, daily and weekly nutrition, shopping
requirements summed across every scheduled meal. Changes persist atomically; stale
browser writes fail rather than overwrite a newer edit. A draft menu can be reviewed
and explicitly approved in the app. Editing food or schedule returns it to draft.
New dishes do not enter the legacy `menu.json`. Old dishes/history remain accessible
as an archive, but none is selected in the new schedule.

Shopping shows full-week requirements and deducts only pantry items with an explicit
matching ingredient/unit link. Reserved legacy breakfast targets are not separately
topped up in this system. Unlinked stock is shown for manual review rather than guessed.
Store availability and price are unknown until verified; no invented prices. Cart-fill
and record-cart remain separate explicit actions; no checkout is implemented.

## R3 — Replacement menu draft and verification

Seed a complete new seven-day proposal with sourced nutrition and Polish recipes,
quick assembly meals and repeated batches. Show its actual calculated energy alongside
the provisional goal; do not silently scale or claim it meets every nutrient target.
Offer an explicit approval button. Present micronutrient gaps honestly, including
missing iodine/biotin data and cooking losses not modelled in raw-ingredient estimates.
The user chooses the menu; approval is the final reviewable step, not a build blocker.

---

# Historical lunch-only specification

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
