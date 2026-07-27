---
name: add-dish
description: Add one dish to data/menu.json from a recipe URL or pasted recipe text. Looks up every ingredient in Frisco then Kuchnie Świata, scales price and nutrition to the recipe amount, sizes the dish to the ~1000 kcal lunch target, and writes it only after the user approves. The only thing that writes to menu.json.
---

# add-dish

Turn a recipe into a complete, priced, calorie-counted dish in `data/menu.json`.

Read `SCHEMA.md` before writing anything — it is the authority on field names and types.
This procedure was extracted from entering the three seed dishes by hand; the
**Operational notes** at the bottom are empirically earned and will save you an hour.

## Hard rules

- **Nothing enters `menu.json` without the user's explicit approval.** Show the full dish and
  wait. This is non-negotiable and a milestone fails outright if it is broken.
- **Ingredient names are the source recipe's own words.** Do not normalise, translate into shop
  language, or slugify. `skinless, boneless chicken thighs` stays exactly that, even though the
  shop calls it `Mięso z udźca kurczaka`. The link to a real product is made by the cart at buy
  time, not here.
- **Prices always come from a shop listing.** Never write a price you did not read off a product.
- **Nutrition comes from the shop's panel where it exists, and from a standard food-composition
  reference where it does not.** Label every line with `nutrition_source` and flag the dish
  `nutrition_estimated` if any line is a reference figure. Never guess, and never pass a reference
  figure off as the shop's.
- **Scale to the recipe amount, never the pack.** 2 tbsp of oil, not the bottle.
- **Frisco wins.** Only tag `kuchnie_swiata` after confirming Frisco genuinely lacks it.
- An ingredient in **neither** shop is flagged, left unpriced, and **does not block the dish**.

## Inputs

Any of: a recipe URL, pasted recipe text, or a handoff from `/find-recipe` (which passes a URL).
All three converge after step 1.

---

## 1. Get the recipe — amounts and yield

You need an ingredient list with **amounts** and the source's **yield**. Without a yield you
cannot honestly scale to a portion count; say so rather than inventing one.

**Normal page:** read it. Prefer the page's JSON-LD — `browse data --jsonld` — over the rendered
text; it is cleaner and survives most paywalls.

**Paywalled Condé Nast (epicurious.com, bonappetit.com):** the rendered text is cut off with
"You've read your last free article", but **the complete recipe is still in the page's JSON-LD** —
ingredients, yield and method. Accept the consent banner first (a button reading `I Accept`), then
`browse data --jsonld`. Note `WebFetch` cannot reach epicurious.com at all; it blocks the crawler.

**YouTube:** the description almost never holds the recipe — check, but expect chapters and an app
plug. Transcripts are **not** reachable through the browser: the caption API returns HTTP 200 with
an empty body and `youtubei/v1/get_transcript` returns 400 `FAILED_PRECONDITION`, logged in or not,
headless or headed. Use `yt-dlp`:

```bash
yt-dlp --skip-download --write-subs --write-auto-subs --sub-langs "en,en-US" \
       --sub-format "json3" -o "cap-<id>" "https://www.youtube.com/watch?v=<id>"
# then join events[].segs[].utf8
```

Before spending effort on a transcript, search for a **written** version of the same recipe — a
Bon Appétit or Epicurious page, or Punchfork, which indexes them and reveals the canonical URL.
A written recipe gives exact amounts and a stated yield; a transcript usually gives neither.

**When the video is a technique lesson** (how to sear a fillet, how to cook rice), it will state no
amounts and no yield at all. Do not reconstruct them. Tell the user what is missing and ask them to
supply it, and record in `source_note` which parts are theirs rather than the source's.

## 2. Decide the portion count and the amounts

- Each dish declares its own `portions` (integer ≥ 1). Most are 2; some, like a single fillet, are 1.
- **Scale the source's amounts from its yield to that portion count.** Do not copy verbatim.
- Then **size to the lunch target**: a portion near ~1000 kcal. You cannot know the total until
  step 4, so expect to come back and trim. Prefer cutting fat and starch (oil, rice, cheese, cream)
  before protein. Protein ~50 g is a guideline, not a floor.
- Record the trim factor and anything user-supplied in `source_note`.

## 3. Look up every ingredient in Frisco

Attach to the user's real Chrome — `browse connect`, then `browse cookie-import-browser chrome
--domain frisco.pl` if the session is a guest. Confirm the header shows their name and a delivery
slot; a guest cart silently stays at 0,00 zł.

Search URL — **percent-encode the query**:

```
https://www.frisco.pl/q,<urlencoded query>/stn,searchResults
```

Then extract the genuine hits. **Real results carry `?context-cookie=` in their href; ad tiles
never do.** This is far more reliable than matching on the product name:

```js
(() => {
  const seen = new Set(), out = [];
  document.querySelectorAll('a[href*="context-cookie"]').forEach(a => {
    const h = a.getAttribute('href').split('?')[0];
    if (seen.has(h)) return; seen.add(h);
    let t = a, hops = 0;
    while (t && hops < 8 && !/\d,\d\d\s*zł/.test(t.innerText || '')) { t = t.parentElement; hops++; }
    const txt = (t ? t.innerText : '').replace(/\s+/g, ' ').trim();
    out.push({ href: h, label: txt.slice(0, 130),
               price: (txt.match(/Cena(?: promocyjna)?\s*(\d+,\d\d)\s*zł/) || [])[1],
               unitprice: (txt.match(/(\d+[.,]\d\d)\s*zł\/(kg|l|szt)/) || [])[0] });
  });
  return JSON.stringify(out.slice(0, 6));
})()
```

Choose by **form first, price second**: the right ingredient in the right state. Mid-shelf, not
premium, not bottom. Take the **unit price** (`zł/kg`, `zł/l`) and scale it to the recipe amount —
that, not the pack price, is what goes on the line. Record the exact listing verbatim in
`product_priced_against`; it is the audit trail.

## 4. Read the nutrition

Open the product page and pull the panel. Frisco ships no JSON-LD; nutrition lives inside an
escaped-HTML `brandbank` blob, always per 100 g/ml:

```js
(() => {
  let h = document.documentElement.innerHTML;
  const i = h.search(/Wartości odżywcze/);
  if (i < 0) return JSON.stringify({found:false});
  let s = h.slice(i, i + 9000)
    .replace(/\\u003C/g,'<').replace(/\\u003E/g,'>').replace(/\\"/g,'"')
    .replace(/<[^>]+>/g,'|').replace(/&nbsp;/g,' ').replace(/[|]+/g,'|').replace(/\s+/g,' ');
  const num = re => { const m = s.match(re); return m ? parseFloat(m[1].replace(',','.')) : null; };
  const kcal = num(/energetyczna \(kcal\)\|([\d.,]+)/i);
  const hasProteinRow = /Białko \(g\)\|/i.test(s);
  const placeholder = (kcal === 0 && !hasProteinRow);   // see Operational notes
  return JSON.stringify({ found: true, placeholder,
    kcal_100:    placeholder ? null : kcal,
    protein_100: placeholder ? null : num(/Białko \(g\)\|([\d.,]+)/i) });
})()
```

Roughly **half of Frisco's range publishes no nutrition**, fresh meat especially. When a product
has none, first try a **sibling product** in the same category — coverage is per product, not per
category. If nothing in the category publishes, use a standard food-composition reference and set
`nutrition_source: "reference"`.

## 5. Anything Frisco lacks, try Kuchnie Świata

```
https://sklep.kuchnieswiata.com.pl/search.php?text=<urlencoded query>
```

They carry Asian and Indian specialities Frisco does not — TRS and Real Thai spices, pastes,
coconut products. Only after both shops come up empty does an ingredient get `flagged: true`,
`shop: null`, all values `null`, and `ingredient_not_found` on the dish.

## 6. Show the user, then write

Present the complete dish: every line with amount, shop, price and nutrition, which figures are
reference rather than shop, the per-portion totals, and any flagged ingredient. **Wait for
approval.** On approval, write `data/menu.json` atomically (temp file, then rename), then:

```bash
python3 checks/run.py
```

`check_menu.py` holds a skill-added dish to exactly the same bar as the hand-entered three. If it
fails, fix the dish — never the check.

---

## Operational notes

Earned while entering the seed dishes. Each one cost real time to discover.

**Frisco search**

- **Encode the query properly.** `q,mieso_mielone_wolowe` with underscores returns a page of pure
  ads and zero beef — it fails silently rather than erroring, which is the dangerous kind of wrong.
- **The same six ad tiles lead every query** regardless of what you search: kiwi, Nałęczowianka
  water, Milka, Ben & Jerry's, turkey fillet, oranges. Never take the first tile.
- **`.product-box_holder` is a trap.** It matches only ad tiles, and their `innerText` is empty
  because they are lazy-rendered — a scraper built on it returns blanks and looks broken rather
  than wrong. Use the `context-cookie` href test instead.
- **Query wording changes everything.** Zero hits usually means your phrasing, not their stock:
  `oregano mielone`→0 but `oregano`→6; `imbir korzeń`→0 but `imbir`→6; `filet z uda kurczaka`→0
  but `udziec z kurczaka`→6. Always retry with a shorter, more generic term before concluding an
  item is unstocked.

**Nutrition**

- **`0.00 kcal` is a placeholder, not a zero.** Frisco serves it for many spices. The discriminator
  is the protein row: a genuinely zero-calorie product (salt) publishes `Białko (g)` too, a
  placeholder publishes no protein row at all. Writing the zero would silently make a spice
  calorie-free and the dish totals would still reconcile perfectly.
- Fresh meat commonly ships only a `Składniki` section — the Sokołów ground beef lists
  `MIĘSO WOŁOWE (100%)` and nothing else.

**Verifying a product really is the right thing.** When the recipe cares about form or purity —
"pure chilli with no other spices or salt", "regular tofu not silken" — the tile name is not enough.
Read the product's own ingredient list out of the same `brandbank` blob:

```js
// sections come as ~:sectionName","<name>","~:content","<escaped html>"
const re = /~:sectionName","([^"]+)","~:content","((?:[^"\\]|\\.)*)"/g;
```

**Do not grep the page text for `Składniki`.** Frisco embeds recipe suggestions on product pages
that begin with exactly that word, so a plain-text search returns someone's stir-fry recipe rather
than the product's composition — and it looks entirely plausible. Two checks this settled:
`KAMIS Chili` lists `chili` alone, so it is pure; `WELL WELL Tofu miękkie` lists calcium sulfate as
coagulant and is labelled `miękkie` rather than `jedwabiste`, so it is pressed block tofu, not
silken. Record the finding in the line's `note` so nobody repeats the work.

**Product form traps** — the cheapest keyword match is often the wrong food:

| Wanted | What you get if careless |
|---|---|
| grated cheddar | slices (`w plastrach`) — this is the classic one |
| fresh cherry tomatoes | tinned (`MELISSA Pomidory koktajlowe 400 g`) |
| whole spice seed | ground (`mielony`) — check, the recipe may need to toast them |
| boneless thigh meat | bone-in `udziec` / `podudzie` / `ćwiartka` |
| pure ground beef | `wieprzowo-wołowe` mix, `metka`, tartare, burgers |
| fermented black beans | tinned black beans (`czarna fasola` → DAWTONA) — a wholly different food |
| scallions / spring onion | chives (`szczypiorek`) or shallot (`szalotka`) |
| fresh produce | juice, purée, baby food, or household cleaner — `ogórek` has returned dish soap |

For fresh produce, prefer the `FRISCO FRESH` line and exclude `sok`/`mus`/`napój`/`dla dzieci`/
`płyn`. Sanity-check that the chosen product is actually the food you meant.

**Things neither shop stocks.** Whole cumin seed — both carry ground only. Fire-roasted tomatoes —
nothing in Poland; price against plain chopped and note the substitution. Shaoxing rice wine —
neither shop; dry sherry is the usual swap but it is the user's call. True Sichuan peppercorn —
KŚ sells Japanese sansho under the name `pieprz syczuański`, a relative, not the same thing.
Brand specifics in a recipe (`preferably S&B` curry powder) are a preference, not part of the
ingredient name; ignore them when matching.

**Kuchnie Świata search.** The site is where the Asian specialities live — doubanjiang, TRS and
Real Thai lines, fermented soy products. Two cautions: its search returns loosely-related products
rather than nothing when it has no match, so read the names and do not assume the first hit is
relevant; and prices scraped by climbing the DOM from a product link pick up a neighbouring tile's
figure. Read the price off the product's own text (`… 368g LKK 18,19 zł/szt`) instead.

**Non-purchased ingredients — leave them out.** Recipes list things you do not buy, water above all.
**Do not carry a water line at all.** It has no place on a shopping list, and every way of encoding
it is wrong: `to_taste` with no price fails the check, a price of `0` claims a shop sells it free,
and `flagged` would put tap water on the list of ingredients the user reviews as unobtainable. Keep
it in the method step, which is where it belongs, and note the omission in `source_note`. The same
goes for anything else the kitchen simply has — ice, boiling water for blanching.

**Sources**

- Condé Nast paywalls hide the rendered recipe but leave it complete in JSON-LD.
- YouTube transcripts need `yt-dlp`; the browser cannot get them.
- Video recipes frequently state no yield. Epicurious 101 technique videos state no amounts either.
