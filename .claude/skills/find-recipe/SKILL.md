---
name: find-recipe
description: Find candidate lunch recipes by cuisine or craving and present them for the user to choose from. Searches the web, reports only what the source pages actually say, and performs NO shop lookups and NO price or calorie calculation. Proposes only — an approved candidate is handed to /add-dish, which is the only thing that writes to the menu.
---

# find-recipe

Find lunch recipes worth adding to the menu. This skill **proposes**; the user decides; `/add-dish`
does the real work of pricing, calorie-counting and writing the dish.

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
- **Report what the page says, not what you remember.** Read each candidate page before listing it.
  A recipe you recall existing is not a candidate; a page you have read is.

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

## Steps

1. **Read `data/menu.json`.** Note what's already there: dishes, cuisines, proteins. This is the
   only file this skill touches, and only for reading.
2. **Interpret the request.** "Thai chicken", "something with beef", "quick weeknight", "I'm bored
   of rice" are all valid. If it's too vague to search on, ask one clarifying question rather than
   guessing broadly.
3. **Search and read.** Aim for **4–6 candidates**, each from a page you have actually opened.
   Prefer pages with a clear ingredient list and a stated yield. Sites that proved reliable earlier
   on this project — Hot Thai Kitchen, The Woks of Life, Red House Spice, Korean Bapsang, Just One
   Cookbook, Maangchi — are a starting point for those cuisines, not a fence and not a hint about
   which cuisine to search. Follow the request wherever it goes.
4. **Present them as a table**, one row per candidate:

   | Dish | Cuisine | Yield (as written) | Time | Protein | Reheats | Source nutrition | Link |

   - **Yield as written** matters: `/add-dish` has to scale it to the dish's portion count, so
     record whether the page says 2 servings, 4, or doesn't say.
   - **Source nutrition** is the page's own numbers, always labelled *unverified*, or "not stated".
   - Add one line per candidate on **why it's worth it** — what it adds to the menu — and any
     honest reservation (long cook, hard-to-find ingredient, doesn't reheat brilliantly).
   - If you suspect an ingredient is specialty (Kuchnie Świata territory rather than Frisco —
     gochujang, doubanjiang, galangal, tamarind, curry roux), say so as a **guess**. Don't check.
5. **Let the user choose.** Use `AskUserQuestion` with `multiSelect: true` so they can approve
   several, or none. "None of these" is a legitimate answer — if it comes back, ask what was wrong
   with them and search again rather than re-presenting the same set.
6. **Hand off.** For each approved candidate, invoke `/add-dish` with the source URL. Note the
   intended portion count if the user said something about it (some dishes only make sense at 1).
   **Stop there.** Don't price anything, don't write the menu, don't start the next search
   unprompted.

## Notes

- If the user rejects a candidate, don't propose it again in this session.
- If a page is paywalled, ad-broken, or has no usable ingredient list, drop it and find another.
  Don't reconstruct a recipe from a summary.
- Dish names in the menu are Polish. You don't have to name a candidate at this stage — that
  happens at `/add-dish` — but suggesting a Polish name is welcome.
- Use the gstack `/browse` skill for browsing. Never the Chrome MCP tools.
