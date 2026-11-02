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

Verified before deployment: all 21 checks pass, including real isolated-Postgres HTTP
flow, concurrent identical receipt requests, revocation, scope restrictions, stale
writes, rollback, partial packs, leftovers and undo. Desktop and 320px browser checks
pass; a 469.5 g correction persists after reload, key creation is masked and revocation
removes access. The initial rejected-request connection reset was resolved by explicit
Content-Length response framing. Production read-only smoke check passes: authenticated context, meal index, recipe
details and six-day shopping preview return 200; anonymous agent access returns 401.
User-confirmed plan quantities and yield also pass save/cook tests without changing
the base recipe. Instinct itself must still be connected by the owner before a real
Frisco cart run can be verified.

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

Verified 2026-11-02: live readback has 4 breakfast recipes, 1 shake, 3 dinners and
6 unchanged lunches; all requested weekly frequencies pass. Fixed pantry definitions
reduced from 46 to 23, preserving products, purchase preferences, minima and aliases.
Production recipe details show the supplied quantities. The subsequently approved
30 g peanut butter portion was saved and read back online, with the old estimate
label removed and other ingredients, meals and pantry settings preserved. Browser
edit/save/reload on isolated data preserves every ingredient field. Live pantry and
weekly shopping checked; fruit remains an unresolved choice. All 19 checks pass
(including reruns after updating the obsolete 21-draft assertion and committing the
intentional pantry update required by the staged-cart guard).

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

# Hosted private planner acceptance (2026-11-02)

- GitHub contains the current app and deployment configuration without credentials.
- Anonymous requests cannot read JSON, export data, or edit state, including through
  direct /api/index access. Reject forged, expired, wrong-audience, unverified-email,
  wrong-owner and wrong-nonce sign-ins. Reject cross-origin writes.
- Successful owner sign-in uses Secure, HttpOnly cookies; logout clears the session.
- Changes persist across independent requests/processes. Concurrent changes to different
  ingredients survive; errors roll back every affected document; repeated seeding and
  deployment cannot overwrite live state. Verify against an isolated database schema.
- Hosted UI and APIs work over HTTPS. Google sign-in must be tested with the real client;
  missing OAuth configuration must be reported as incomplete, never replaced by public access.
- Verify category/minimum pantry and existing week/recipe flows before final deployment.

---

# Category pantry and minimum-stock acceptance (2026-11-02)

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

# Pantry removal acceptance (2026-11-02)

1. An empty permanent ingredient can be removed and stays absent after reload.
2. Removing a stocked ingredient deletes only its linked product records, including
   products matched through explicit aliases. Unrelated products, purchasing choices
   and alias grouping survive. Recipe requirements remain in shopping calculations.
3. Confirmation identifies the ingredient and affected packs; cancel does not write.
   Invalid requests leave the file byte-for-byte unchanged. All writes remain atomic.
4. Re-adding a real product after removal makes that stock visible; it is not silently
   counted while hidden. Existing cook/undo and shopping checks remain valid.
5. Bread has one permanent row, Chleb pełnoziarnisty. All four previous names map to
   that row, compatible stock aggregates once, and draft recipes use the chosen bread.
6. Verify remove/reload with an isolated HTTP flow, and inspect remove/cancel and
   compact desktop/mobile controls in the browser. Do not remove real stock in tests.

Verified 2026-11-02: isolated HTTP removal/reload, preserved purchase preferences,
recipe-save persistence, alias shopping, invalid-write rejection and re-add pass.
Browser cancel and delete/reload passed for empty and stocked ingredients. Search
survives; focus returns to search after removal. Actual pantry has one bread row;
8 draft bread ingredient references were updated with stock/preferences preserved.
Suite: 12/13 pass. Existing staged-cart failure remains: `data/pantry.json differs
from the committed version — fill-cart must never write the pantry; that is
record-cart's job`.

---

# Photo menu acceptance (2026-11-02)

- Menu has three cards per row on desktop and two on phones, including at 320px.
- All 27 meals have loading images; the 21 generated images show “Poglądowe”, while
  original lunch photos do not. Badge classification comes from photo metadata.
- Tabs, recipe opening, original lunch navigation and draft labels still work.
- Inspect desktop/mobile screenshots, image loading and overflow in /browse.
  This is a presentation change; no new layout unit tests are required.

Verification on 2026-11-02: browser confirmed all 27 images decode successfully;
21 illustrative badges and zero on original lunches; 3 columns at 1440px and 2 at
390px/320px without page overflow; draft modal and original lunch navigation work.
No console errors. Existing suite: 11/12 pass, with the same pre-existing staged-cart
failure: `data/pantry.json differs from the committed version — fill-cart must never
write the pantry; that is record-cart's job`.

---

# Daily usability acceptance criteria (2026-11-01)

1. Pantry presents compact aligned rows with ingredient, real product/pack, directly
   editable whole-pack stock and a labelled Kup checkbox. Empty staples remain visible;
   setting stock for an unconfigured ingredient collects a real pack size first.
2. Search and stock/purchasing filters remain active through saves and reloads. Empty
   search results offer a clear reset. Keyboard users can edit quantities with Enter/Tab.
3. Rapid edits are saved in order, never silently discarded while another write is
   pending. Invalid edits do not change persisted data; a failed save is visibly reported.
4. Adding or editing a product uses a focused form with labels, existing ingredient
   choices and cancel/save. Existing pack size/name/unit/quantity can be corrected without
   deleting the product, losing buying preferences, or creating duplicate stock.
5. Weekly view preserves selected day/tab on reload; draft approval is unavailable with
   an explanation when meals/energy data are incomplete. Meals precede secondary nutrient
   details on narrow screens. Recipe browsing exposes the seven options without large cards.
6. Verify stock edit/reload, pack correction, Kup toggle/reload, rapid edits, invalid input,
   filters, empty results, and keyboard flow on isolated data; inspect desktop/mobile layout.


Verification on 2026-11-01: 11/12 checks pass, including atomic product corrections,
invalid-edit rejection and existing isolated HTTP flows. Browser checks on an isolated
pantry passed for add/edit/reload, Kup routing, filters/reset, Enter/blur saves, rapid
queued edits, an actively typed value surviving refresh, opening an editor immediately
after a quantity edit, and simulated failed-save recovery. Desktop shows 12 rows in the
first 1440×900 viewport (previously 3); page height fell from 8347 to 2831 px. At 390 px
there is no page overflow; meals precede nutrients. Day/tab selection persists on reload.
The pre-existing staged-cart check still fails: `data/pantry.json differs from the
committed version — fill-cart must never write the pantry; that is record-cart's job`.
No real pantry quantities or purchasing choices were changed by these UI checks.

---

# Meal library and pantry acceptance criteria (2026-11-01)

1. Four recipe tabs expose seven breakfast, seven shake, six original lunch and
   seven dinner recipes. Drafts show names/ingredients with missing quantities,
   never invented calories or a complete shopping total. Reload preserves edits.
2. The week schedules the 21 agreed draft meals and original five lunch portions;
   unfilled lunches and unknown quantities remain explicit. Incomplete menus cannot
   be approved or exported as a complete cart. Original menu/plan files are preserved.
3. Staples stay visible with no stock; lunch-only stock disappears at zero and
   reappears on replenishment/undo. Shared ingredients appear only under staples.
4. The pantry checkbox is labelled "Kup": checked allows online buying, unchecked
   means self-buy. It defaults to checked when no preference is saved.
   Buying preference persists atomically, follows explicit ingredient links across
   products and meal types, and survives zero stock. Self-buy requirements remain
   visible but never appear in online cart lines, including legacy lunch exports.
5. Shared stock is allocated once per compatible unit. No guessed g/ml/unit conversion.
   Unknown draft quantities must not appear as zero or silently understate a total.
6. HTTP happy path: read draft → edit/reload → assign stock to staple → mark self-buy
   → reload → shopping routing reflects preference → deplete/refill stock. Invalid
   inputs leave disk unchanged; checks use isolated data. Existing checks still run.
7. Browser checks cover recipe tabs/details, pantry preference and stock edits/reload,
   incomplete weekly shopping, and desktop/narrow layouts without browser errors.

Verification on 2026-11-01: 10/11 checks pass, including isolated HTTP draft
editing, self-buy routing, shared-stock depletion/replenishment, and lunch-selection
sync into the combined week. Desktop and 390px browser checks pass; no console
errors or page overflow. The existing August legacy cart still fails with:
`data/pantry.json differs from the committed version — fill-cart must never write
the pantry; that is record-cart's job`. No cart was filled or recorded in this task.

---

# Repeating full-day planner acceptance criteria (2026-09-09)

These criteria govern the new system; historical checks below still protect the archive.

1. A user sees exactly seven days and all scheduled eating occasions, with the same
   schedule after reload and without regeneration when the calendar week changes.
2. Scheduling two portions doubles all recipe nutrients and shopping quantities.
   Recipe batch yield is divided out exactly once. Weekly averages divide by seven,
   not by occupied days or unique recipes. Repeated ingredients aggregate once.
3. A missing nutrient makes its total incomplete. A sourced zero remains known zero.
   A partly empty day is visibly incomplete. No false 100%-covered vitamins.
4. Invalid/nonfinite/negative values, missing recipe references, invalid days, malformed
   nutrient data and stale revisions are rejected with no write. User strings render
   as text. Sources are restricted to public HTTP(S) links.
5. A save is on disk before success is returned and survives a server restart/read.
   A second editor cannot overwrite the first editor's save silently.
6. The core HTTP happy path is read → edit portions/target → reload → nutrition and
   shopping reflect edits → approve draft. A later schedule/recipe edit revokes approval.
   Tests run against isolated data, never real meal or pantry files.
7. Shopping covers every ingredient from every meal; linked stock is deducted at most
   once, legacy reserved top-ups are absent, and unverified shop availability stays explicit.
8. Browser verification: desktop and narrow layouts; change day, inspect a recipe,
   open nutrition and shopping, save a change/reload on isolated data; no browser errors.
9. Every seeded nutrient value traces to a saved USDA record with the same units;
   missing values stay null. No old dishes occur in the replacement draft.

10. A staged full-week cart traces to the approved menu revision and its exact
    shopping snapshot; changing the menu invalidates the cart handoff. The pantry
    fingerprint is captured before filling, never compared with an unrelated git commit.

Verification on 2026-09-09: `checks/check_week.py` passes (arithmetic, missing values,
source-row provenance, validation, persisted HTTP edits, approval and cart revision).
Desktop and 390px browser flows pass, including recipe creation/editing and reload.
Full suite: 9/10 pass. Legacy `check_cart_pending.py` reports the pre-existing
pantry-versus-committed-version mismatch for the existing legacy pending cart.
New checks use isolated data; the legacy pantry-write check restores its input.

---

# Meal Planner — Verifier

What "done and correct" means, per milestone, and how each criterion is actually checked.

Read `SPEC.md` first. This file exists so quality is measurable instead of felt, and so a milestone
can be rejected on evidence rather than vibes.

---

## Testing philosophy for this project

Few tests, chosen deliberately. The filter is: **if this were subtly wrong, would I notice by
looking at it?** No → test it. Yes → skip it.

**Tested here:**
- The planner's selection and scoring rules (nutrition gate, variety, recency) — a plan that
  averages 780 kcal instead of 1000 looks perfectly fine on screen.
- Shopping-list math: aggregation across dishes, the pantry diff, the reserved breakfast set.
- Pantry writes and cook deduction — persisted state, so errors compound silently across weeks
  instead of failing loudly.
- One end-to-end happy path: seed data → plan → shopping list → record a cart → cook → pantry
  reflects it.

**Not tested:** page layout and styling, the local server's glue, browser automation internals,
anything I'd throw away rather than fix.

**Checks are runnable scripts, not a framework.** Each lives under `checks/` and must run without me
and fail loudly with a non-zero exit and a readable message. `python3 checks/run.py` runs all of
them.

---

## M1 — Data model + the 3 seed dishes

### Done when

1. `data/menu.json` exists and holds exactly the 3 dishes I provided, and nothing invented.
2. Every dish has: id, name, cuisine, source link, photo path, prep/cook time (one session),
   rating (may be null), ingredient list, recipe steps, per-portion kcal, per-portion protein,
   per-portion price.
3. Every ingredient line has: name **as the source recipe writes it**, amount, unit, shop tag, price
   for that amount, kcal for that amount.
4. Shop tags obey Frisco priority — nothing is tagged `kuchnie_swiata` if Frisco carries it.
5. Ingredients found in neither shop are flagged, unpriced, and do not break the dish.
6. Each dish carries its **own `portions` field** (an integer ≥ 1) and its ingredient amounts match
   it. No global portions value exists. Prep time is not divided per portion.
7. `data/pantry.json` schema exists and is documented, even if empty at this point.
8. Both schemas are written down in `CLAUDE.md` or a schema note — not implied by the data alone.

### How it's verified

| Criterion | Check |
|---|---|
| 1, 2, 3, 5, 6 | `checks/check_menu.py` — automated. Every dish has all required fields; every ingredient line has all required fields; a flagged ingredient has no price rather than a zero price; `portions` is an integer ≥ 1. |
| Dish totals | `checks/check_menu.py` recomputes per-portion kcal, protein and price as `sum(ingredient lines) / dish.portions` and asserts it matches the stored dish value within rounding. Catches the arithmetic silently drifting — and catches a dish whose portions field and amounts disagree. |
| 3 (names) | **Manual.** I open each dish against its source page and confirm the ingredient names are the recipe's words, not shop product names. This is the one thing a script cannot judge. |
| 4 | **Manual spot-check.** For each ingredient tagged `kuchnie_swiata`, I confirm Frisco genuinely lacks it. Small enough to eyeball at 3 dishes. |
| 7, 8 | **Manual.** The schema note exists and matches the files. |

### Reject if

- A **price** was written that wasn't taken from a shop listing, or a price appears for an
  ingredient that was never found.
- A **nutrition** figure was guessed. Frisco publishes no nutrition panel for a large share of its
  range — fresh meat especially — so kcal and protein may come from a standard food-composition
  reference where the shop has none. Such a line must say so in `nutrition_source`, and its dish
  must carry `nutrition_estimated`. An unlabelled reference figure, or a figure from neither the
  shop nor a reference, fails.
- A shop's own **placeholder** was taken at face value. Frisco serves `0.00 kcal` with no protein
  row for many spices; that is an absence, not a zero, and must be treated as one.
- Ingredient names have been normalised, translated into shop language, or slugified.
- The dish's stored totals don't reconcile with its ingredient lines.

---

## M2 — `/add-dish` skill

The skill is a written procedure, extracted from having done M1 by hand. Its correctness is judged
by the output it produces, not by reading the instructions.

### Done when

1. It takes a recipe URL **or** pasted recipe text and produces a complete dish in `menu.json`.
2. It looks up **every** ingredient in Frisco and Kuchnie Świata, with Frisco priority.
3. Prices and calories are scaled to the recipe amount, never to the pack.
4. Ingredients found in neither shop are flagged and left unpriced.
5. The recipe is **scaled** from the source's yield to the dish's declared portion count, and that
   count is written onto the dish.
6. Ingredient names are carried over in the source recipe's own words.
7. **Nothing enters `menu.json` without my explicit approval.**
8. What was learned during M1 about shop search is written into the skill — ad tiles, wrong product
   forms, produce that returns non-food matches, items only Kuchnie Świata carries.

### How it's verified

| Criterion | Check |
|---|---|
| 1–4, 6 | **`checks/check_menu.py`, unchanged, run on the real menu after the addition.** A 4th dish added by the skill is held to exactly the same bar as the hand-entered three. This is the whole reason M1's check is a script and not a manual pass. |
| 5 | **Manual against the source page.** Confirm the amounts were scaled from the source's yield to the dish's declared portions, not copied verbatim. A script cannot know the source's yield. |
| 6 | **Manual, same as M1.** Confirm the names are the recipe's words, not shop product names. The check can only see that a name exists, not that it wasn't normalised. |
| 7 | **Manual, and non-negotiable.** If a dish ever appears in `menu.json` I didn't approve, the milestone fails. |
| 1 (both inputs) | Add one dish from a URL and one from pasted text. Both must work. |
| 8 | **Manual read of the skill.** If it says nothing M1 didn't already know, the extraction didn't happen. |

### Reject if

- A dish is added without my approval.
- A skill-added dish would fail `checks/check_menu.py`.
- A price was written that wasn't taken from a shop listing, or a nutrition figure was guessed
  rather than taken from the shop or a labelled reference (same bar as M1).
- The skill re-derives shop behaviour from scratch instead of carrying M1's findings forward.

---

## M3 — Menu web page

### Done when

1. The page lists all menu dishes with photo, name, prep time, per-portion kcal, protein and price.
2. Opening a dish shows the full ingredient table (name, amount, unit, shop, price for that amount,
   kcal for that amount), all recipe steps, source link and rating.
3. Flagged (not-found) ingredients are visibly marked as such rather than shown as free.
4. The page reads `data/menu.json` directly. No duplicated or transformed copy of the data exists.

### How it's verified

**Manual, by looking.** This is presentation — if it's wrong, I'll see it. No automated test.

One non-obvious check: **change a number in `menu.json` by hand, reload, and confirm the page shows
the new value.** That proves there's no cached or duplicated data layer, which is criterion 4 and
the one thing that isn't visible by looking.

---

## M4 — Pantry

### Done when

1. `data/pantry.json` holds the breakfast/dinner set, each item with a target (`cel`).
2. Items recorded from carts have **no** target.
3. The pantry page can change a quantity, add an item and remove an item.
4. **Every edit is on disk before the page finishes responding.** No save button, no batching.
5. The local server reads and writes the JSON atomically — an interrupted write never truncates the
   file.

### How it's verified

| Criterion | Check |
|---|---|
| 4 | **The core check of this milestone, done manually once and then automated.** Click a quantity up in the browser, then `cat data/pantry.json` in a terminal — the new value is already there. `checks/check_pantry_write.py` automates it: start the server, POST an edit, read the file from disk, assert the change landed, restore the original. |
| 1, 2 | `checks/check_pantry.py` — automated. Every breakfast/dinner item has a target; no cart-recorded item has one; required fields present; quantities are whole units (no partials, per spec). |
| 3 | **Manual.** Do all three actions in the browser. |
| 5 | **Manual code read.** Writes go to a temp file and are renamed over the target. |

### Reject if

- The page keeps state the files don't have, or needs a refresh/export step for Claude to see an
  edit. That is hard requirement #2 in the spec and it fails the milestone outright.

---

## M5 — Weekly planner

This is the rule-heavy milestone. It gets the most automated coverage, because a wrong plan looks
exactly like a right one.

### Done when

1. A plan picks **exactly 3 dishes**. Total lunches = the sum of their `portions`, so **5 or 6**.
   The plan **states the lunch count**, and a 5-lunch week is a valid result, not an error.
2. Average lunch nutrition sits in the kcal band: **~850–1150 kcal**, averaged **per lunch —
   weighted by portions**, not a mean across the 3 dishes. If no combination in the menu can
   satisfy the kcal band, the plan says so explicitly rather than silently returning a bad pick.
   **Protein is reported, not gated.** ~50 g per lunch is the guideline; the plan states the
   figure so it can be judged, and a pick is never rejected for falling under it.
3. Variety rules hold: no dish repeated within a plan, and the pick avoids dishes from recent plans
   where the menu is big enough to allow it.
4. **Price never influences selection.** Feeding the planner a menu with wildly different prices and
   identical nutrition produces a pick unchanged by price.
5. The shopping list is names + quantities + shop only. **No product IDs anywhere in the output.**
6. Quantities are the summed recipe amounts in cart-actionable units (ml / g / pieces). No pack
   rounding in the plan.
7. The pantry diff is correct: on-hand quantities reduce the list; the **breakfast/dinner set is
   reserved** and is never drawn down by a lunch ingredient.
8. Weekly list = (top-up of breakfast items to their target) + (full lunch need).
9. Every ingredient of every planned dish is either covered by the pantry or on the list —
   nothing silently disappears.
10. I can swap any of the 3 dishes and the plan recomputes nutrition and the shopping list.
11. The plan is saved with its date, and history is queryable for recency scoring and for "what have
    I already made".

### How it's verified

| Criterion | Check |
|---|---|
| 1, 2, 3 | `checks/check_planner.py` — automated, using **fixture menus, not the real one.** Includes a menu where the nutrition band is unsatisfiable and asserts the planner reports failure instead of returning a pick. |
| 2 (weighting) | `checks/check_planner.py` — a fixture where dish-mean and portion-weighted mean differ: two 2-portion dishes at 900 kcal plus one 1-portion dish at 1300. The dish mean is ~1033; the per-lunch mean is 980. Assert the planner reports 980. A planner that averages across dishes passes every other check and is still wrong. |
| 4 | `checks/check_planner.py` — two fixture menus identical except for price; assert the same selection. This is the cheapest possible guard on a rule I care about and would never notice being broken. |
| 5 | `checks/check_planner.py` — assert no field resembling a product ID (`pid`, `ks_id`, numeric-only product keys) appears anywhere in the emitted shopping list. |
| 6, 7, 8, 9 | `checks/check_shopping.py` — automated, fixture-based. Includes the specific case that broke last time: a lunch dish needing an ingredient the breakfast set also holds (eggs). Assert the breakfast stock is untouched and the full lunch need is on the list. Assert coverage: every planned ingredient is have-or-buy. |
| 10 | **Manual** in the browser, plus one scripted swap in the E2E path below. |
| 11 | `checks/check_planner.py` — generate two plans on different dates, assert both are on disk and the second's recency scoring saw the first. |

### Reject if

- The planner returns a pick that fails the nutrition gate without saying it failed.
- Any product ID reaches the shopping list.
- The breakfast set gets drawn down by a lunch dish.

---

## M6 — Cart fill skill

Browser automation against live shops. Correctness here is judged against a **real cart**, not a
test double — there is no honest way to fake it.

### Done when

1. It reads the plan's shopping list and fills the Frisco cart from it, then Kuchnie Świata for
   items only they carry.
2. **Every item in the cart traces back to a line on the shopping list.** No off-plan items.
3. **It stops before checkout.** Nothing is ever bought.
4. Long-life staples (soy sauce, oil, rice, vinegar, pastes) are bought in larger value packs, not
   the smallest bottle.
5. Ads in Frisco search results are not mistaken for matches, and the wrong product form (powder vs
   paste, dried vs fresh) is rejected.
6. It stages what it added into a pending file and **does not touch `pantry.json`**.
7. If it can't find something, it says so and leaves that line unfilled rather than substituting
   silently.

### How it's verified

**External signal — a real cart, reviewed line by line.** After a run:

| Criterion | Check |
|---|---|
| 2 | I diff the cart contents against `plan.json`'s shopping list. **Every cart line maps to a list line, and every list line is either filled or reported unfilled.** This is the check that catches last time's failure, where the cart was filled from raw recipes and contained items in no plan at all. |
| 3 | The order is not placed. Verified by the fact that I place it myself. |
| 4, 5 | I eyeball pack sizes and product forms in the cart. Visible by looking. |
| 6 | `git status` / read `data/pantry.json` after the run — unchanged. Automatable as a one-line assertion in the E2E check. |
| 7 | Unfilled lines are reported in the skill's output, not discovered by me at the cart. |

### Reject if

- A single item in the cart isn't on the shopping list.
- The pantry changed.
- Anything was purchased.

---

## M7 — Record cart + cook/deduct

Persisted state. Errors here compound silently, so this gets real automated coverage.

### Done when

1. Record-cart runs **only when I trigger it**, never automatically after cart fill.
2. It commits staged items into `pantry.json` with the **actual product name, real pack size and
   quantity bought** — not recipe language, not catalog values.
3. Each recorded item stores **which shopping-list ingredient it was bought against.**
4. Recorded items have no target, so they never auto-replenish.
5. The pending/staged file is removed after a successful commit, and left intact if the commit
   fails.
6. Marking a dish cooked deducts the dish's own ingredient amounts (as stored, for its declared
   portions) from the pantry in whole units.
7. Deduction finds the right pantry item via the link from criterion 3.
8. Undoing a cooked mark refunds exactly what was deducted.
9. Cooking history shows what I made and when.

### How it's verified

| Criterion | Check |
|---|---|
| 2, 3, 4, 5 | `checks/check_record_cart.py` — automated against a fixture staged cart. Assert real product names and pack sizes landed, the ingredient link exists, no targets were added, and the pending file is gone. Then a failure case: a malformed staged file leaves both `pantry.json` and the pending file untouched. |
| 6, 7, 8 | `checks/check_cook.py` — automated. Cook a fixture dish, assert the expected pantry deltas on the linked items and nothing else. Then undo and **assert the pantry is byte-identical to before the cook.** Round-tripping is the cheap way to catch deduction bugs. |
| 1 | **Manual code read** plus the fact that nothing chains the two skills. Also asserted in M6: after cart fill, the pantry is unchanged. |
| 9 | **Manual.** Visible by looking. |

### Reject if

- Pantry holds recipe-language names or catalog pack sizes instead of what I actually bought.
- Cook → undo doesn't return the pantry to its exact prior state.
- Record-cart ever runs without me asking.

---

## M8 — `/find-recipe` skill

### Done when

1. Given a cuisine or craving, it returns candidates with source link, prep time, ingredient
   overview, and any source-stated nutrition **marked unverified**.
2. **It performs no shop lookups and computes no prices at the candidate stage.**
3. It does not write to `menu.json` itself. An approved candidate is handed to `/add-dish`.

### How it's verified

**Manual.** I can see whether candidates arrived with prices attached, and whether anything reached
the menu without going through `/add-dish`.

### Reject if

- Candidate results triggered shop lookups.
- It writes to `menu.json` directly.

---

## End-to-end happy path

One check that runs the whole flow. Its job is catching **wiring breakage**, which is where things
actually break — not logic detail, which the per-milestone checks cover.

`checks/check_e2e.py`, on a throwaway copy of the data directory:

1. Seed a menu (enough dishes for a valid pick) and a pantry with a breakfast set.
2. Generate a plan. Assert exactly 3 dishes, a stated lunch count of 5 or 6 that equals the sum of
   the picked dishes' portions, and nutrition inside the band.
3. Assert the shopping list is non-empty, ID-free, and covers every planned ingredient.
4. Swap one dish. Assert nutrition and the shopping list both changed.
5. Record a fixture staged cart. Assert the pantry gained real products with ingredient links.
6. Generate a plan for the same dishes again. Assert the newly recorded stock **reduced** the list.
7. Cook a dish. Assert the linked pantry items went down and history gained an entry.
8. Undo. Assert the pantry is identical to step 6's state.

Runs without me. Non-zero exit on any failure. The real `data/` directory is never touched.

---

## Second-check

Two places where I want a second pair of eyes rather than a green script:

- **After M1, and again on M2's first skill-added dish** — have a fresh model read the dish against
  its source page and answer: are the ingredient names the recipe's own words, do the amounts match
  the dish's declared portions, and is anything priced that shouldn't be? Name normalisation and
  quietly invented
  numbers are exactly the failures a script can't see.
- **After M6's first real cart** — before I check out, have the cart read back against the shopping
  list independently. Off-plan items in the cart cost real money, and that failure has already
  happened once on this project.
