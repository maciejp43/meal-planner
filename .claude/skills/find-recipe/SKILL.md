---
name: find-recipe
description: Find candidate lunch dishes by cuisine or craving. Works in two stages — first proposes dish ideas as plain descriptions for the user to react to, then searches for real recipes only for the ideas he liked. Reports only what the source pages actually say, and performs NO shop lookups and NO price or calorie calculation. Proposes only — an approved recipe is handed to /add-dish, which is the only thing that writes to the menu.
---

# find-recipe

Find lunch recipes worth adding to the menu. This skill **proposes**; the user decides; `/add-dish`
does the real work of pricing, calorie-counting and writing the dish.

It runs in **two stages, with the user in between**:

1. **Ideas** — dish concepts described in a sentence each, no searching, no links. The user says
   which sound good.
2. **Recipes** — search and read actual pages, but **only for the ideas he liked**. He then picks
   the ones whose recipes hold up.

Never collapse the two. Turning up with a table of links before he has reacted to the ideas wastes
the work of reading pages for dishes he didn't want, and it pushes him to judge a dish by whatever
page happened to rank first.

Read `SPEC.md` and `CLAUDE.md` if you haven't this session.

## Hard rules

- **No shop lookups. No prices. No calorie calculation.** That is `/add-dish`'s job and it happens
  only for a candidate the user approved. Searching Frisco or Kuchnie Świata here is a failure of
  this skill, not a helpful extra.
- **Never write to `data/menu.json`.** Read it (to avoid proposing duplicates), never modify it.
  If the user approves a candidate, hand it to `/add-dish`.
- **Never invent a number.** Report the source page's own nutrition figures, marked unverified, or
  say the source doesn't state them. Do not estimate kcal or protein to fill a gap — a confident
  wrong number is worse than a blank, because `/add-dish` computes the real one later anyway.
- **Report what the page says, not what you remember.** This binds stage 2: read each candidate page
  before listing it. A recipe you recall existing is not a candidate; a page you have read is.
  Stage 1 runs on general knowledge of what a dish *is*, which is fine — but it must therefore carry
  no numbers, no links, and no claims about a specific recipe.
- **A stage-1 idea is not a promise.** If searching turns up no page worth using for an idea he
  liked, say so plainly and drop it. Don't substitute a different dish under the same name, and
  don't pad the recipe table back up to the count he asked for.

## What makes a good candidate

**Search for what the user asked for, and nothing else.** This skill holds no record of what he
likes or dislikes — no favoured cuisines, no excluded ingredients, no preferred proteins. He states
what he wants each time he asks. Never narrow a search, drop a candidate, or steer toward a cuisine
on a guess about his taste. If a request is broad, present a broad set and let him choose.

The only screening is functional: the menu exists to produce ~1000 kcal / ~50 g protein lunches,
cooked once and eaten across two days. Screen for that before presenting anything:

- **Protein-forward.** A substantial meat, fish, egg, tofu or legume component. A dish that is
  mostly vegetables and rice can't reach 50 g protein and will never be picked by the planner.
  Judge this qualitatively from the ingredients — do not put a number on it.
- **Reheats well.** Lunches are eaten over two days, often cold-stored and microwaved. Stews,
  braises, curries, rice bowls and noodle dishes with sauce are good. Anything that depends on
  crispness, à la minute assembly, or a runny egg is a poor fit. Say so when it applies.
- **One cooking session, roughly 60 minutes or less** of combined prep and cook. Longer is
  acceptable if the dish is worth it, but flag it — a 3-hour broth is a real cost.
- **Not already in the menu.** Read `data/menu.json` first and skip anything already there or
  obviously the same dish under another name.
- **Variety against what's already there.** Where the request leaves room, prefer candidates that
  add a protein or a cooking method the menu is thin on, and mention what each adds. This is about
  coverage, not taste — it never overrides what he actually asked for.

Do not screen on price, on ingredient availability, or on anything you believe about his taste.
Cost is his manual call later, availability is discovered by `/add-dish`, and taste is his to state.

## Stage 1 — ideas

1. **Read `data/menu.json`.** Note what's already there: dishes, cuisines, proteins. This is the
   only file this skill touches, and only for reading.
2. **Interpret the request.** "Thai chicken", "something with beef", "quick weeknight", "I'm bored
   of rice" are all valid. If it's too vague to propose against, ask one clarifying question rather
   than guessing broadly.
3. **Propose dish ideas — no searching yet.** Offer **6–8 ideas**, more than he asked for, since some
   will die at stage 2. One line each, in plain language:

   > **Ragù bolognese** — long-simmered beef and pork mince in tomato and wine, tossed with
   > tagliatelle. Reheats better on day two than day one. Adds the menu's first pasta.

   Say what the dish *is* and what it adds. Screen every idea against **What makes a good candidate**
   above before it goes on the list — that filter applies here, not just at stage 2, so he never
   picks an idea that was never going to work. Flag the known cost of an idea up front: a long cook,
   a likely specialty ingredient, a texture that won't survive reheating.

   No links, no nutrition numbers, no times more precise than "about an hour" — you haven't read a
   recipe yet, and a number you produce here is invented. Group by cuisine or protein if that makes
   the set easier to scan.
4. **Ask which sound good.** `AskUserQuestion` with `multiSelect: true`. He may pick fewer than he
   originally asked for, or none. "None of these" means ask what was wrong and propose a different
   set — not re-present the same one.

## Stage 2 — recipes

5. **Search and read, only for the chosen ideas.** One good page per idea; if the first is unusable,
   find another for that same idea. Prefer pages with a clear ingredient list and a stated yield.
   Sites that proved reliable earlier on this project — Hot Thai Kitchen, The Woks of Life, Red
   House Spice, Korean Bapsang, Just One Cookbook, Maangchi, RecipeTin Eats, Sip and Feast — are a
   starting point, not a fence and not a hint about which cuisine to search.

   If two pages for the same idea differ enough to matter — a 30-minute version and a 3-hour one —
   present both as separate rows and let him decide. That's a real choice, not clutter.
6. **Present them as a table**, one row per candidate:

   | Dish | Cuisine | Yield (as written) | Time | Protein | Reheats | Source nutrition | Link |

   - **Yield as written** matters: `/add-dish` has to scale it to the dish's portion count, so
     record whether the page says 2 servings, 4, or doesn't say.
   - **Source nutrition** is the page's own numbers, always labelled *unverified*, or "not stated".
   - Add one line per candidate on **why it's worth it** — what it adds to the menu — and any
     honest reservation (long cook, hard-to-find ingredient, doesn't reheat brilliantly).
   - If you suspect an ingredient is specialty (Kuchnie Świata territory rather than Frisco —
     gochujang, doubanjiang, galangal, tamarind, curry roux), say so as a **guess**. Don't check.
   - Note explicitly where a recipe **contradicts the idea he approved** — he said yes to a
     description, and if the page turns out to be a 3-hour braise or leans on an ingredient the idea
     didn't imply, that changes the decision he already made.
7. **Let the user choose.** Use `AskUserQuestion` with `multiSelect: true` so they can approve
   several, or none. Liking an idea at stage 1 is not approval of the recipe — he confirms again
   here, on the real page. "None of these" is a legitimate answer; ask what was wrong and search
   again rather than re-presenting the same set.
8. **Hand off.** For each approved candidate, invoke `/add-dish` with the source URL. Note the
   intended portion count if the user said something about it (some dishes only make sense at 1).
   **Stop there.** Don't price anything, don't write the menu, don't start the next search
   unprompted.

## Notes

- If the user rejects something, don't propose it again in this session — at either stage. An idea he
  passed over at stage 1 doesn't come back as a recipe at stage 2.
- If a page is paywalled, ad-broken, or has no usable ingredient list, drop it and find another.
  Don't reconstruct a recipe from a summary.
- Dish names in the menu are Polish. Stage 1 ideas can be named however reads clearest — English or
  Polish, the common name of the dish. The real naming happens at `/add-dish`, but suggesting a
  Polish name is welcome.
- Use the gstack `/browse` skill for browsing. Never the Chrome MCP tools.
