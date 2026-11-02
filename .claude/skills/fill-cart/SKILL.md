---
name: fill-cart
description: Fill the Frisco and Kuchnie Świata carts from the current weekly plan's shopping list. Searches each shop BY INGREDIENT NAME and chooses the concrete product itself. Adds only what is on the list, stops before checkout, never pays, and never touches the pantry.
---

# fill-cart

## Current full-week system (2026-09-09) — takes precedence below

When `data/week.json` exists, do not use legacy `data/plan.json` or regenerate lunches.
Run `python3 scripts/week.py --shopping`. It refuses unapproved draft menus. Its JSON
is the exact shopping handoff: `shopping_list.lunch` contains ALL meals and drinks,
not just lunch; `pantry_topup` is deliberately empty. `shop: null` means unverified:
search Frisco first, then Kuchnie Świata. Do not treat it as unavailable.
Review `unlinked_pantry` before filling; ask the user about existing unlinked stock
if needed. Drinking water can be tap water; do not add bottled water unless requested.
Ingredient amounts are edible grams: preserve the list amount but explain any
conversion to purchasable fruit with peel or eggs with shells. Never guess product
nutrition or silently treat a different product as an exact nutrition match.

Keep the returned object as `shopping_snapshot`; stage it in `cart_pending.json`
alongside `week_revision`, `plan_date` copied from its date, and
`pantry_before_sha256` (SHA-256 of pantry.json bytes read BEFORE any cart action).
Use `for: lunch` for every ingredient purchase for compatibility with record-cart.
Each `bought_against` is the exact full-week ingredient name. A skipped line (including
tap water) goes in `unfilled` with a reason. The existing no-checkout/no-pantry-write
rules and browser operational instructions still apply. The legacy list-reading
step below applies only when week.json is absent.

Fill the online carts from `data/plan.json` → `shopping_list`. The plan gives **names + amounts +
shop**, never product IDs; **you** choose the concrete product. This is the only place product
choice happens, and it happens at buy time on purpose — see `SCHEMA.md`.

Read `SCHEMA.md` for `data/cart_pending.json` before writing anything.

## Hard rules

- **Only add what is on `plan.json`'s `shopping_list`.** Never add anything else. If you think
  something is missing, report it — do not add it. This is the rule that broke last time: filling
  was done from raw recipes rather than from the list, and off-plan items (oyster sauce, assorted
  Kuchnie Świata pastes) ended up in the cart.
- **Stop before checkout. Never pay, never confirm an order.**
- **Never touch `data/pantry.json`.** Staging goes to `data/cart_pending.json`. Committing it to the
  pantry is a separate, user-triggered step (`/record-cart`). Do not run it, do not suggest chaining.
- **If you cannot find something, say so and leave the line unfilled.** Never substitute silently.
  A substitution is a decision the user makes, not one you make quietly.

## 1. Read the list

```bash
python3 -c "
import json; p=json.load(open('data/plan.json'))
print(p['date'], p['lunches'], 'lunches')
for s in ('lunch','pantry_topup','covered','unavailable'):
    print(s, len(p['shopping_list'][s]))"
```

Four sections, and they are not interchangeable:

| Section | What to do |
|---|---|
| `lunch` | **Buy.** Ingredient names with an amount in `g`/`ml`/`szt` and a shop |
| `pantry_topup` | **Buy.** Real product names with a `packs` count — the breakfast/dinner set, topped up to `cel`. **Do not skip these**; a past run missed the whole set |
| `covered` | **Do not buy.** Already in the pantry |
| `unavailable` | **Do not buy online.** In neither shop. List them for the user to source elsewhere |

Amounts are the summed recipe need for **this week's lunches** — the plan already scaled them from
each dish's own `portions`. A week is 3 dishes and 5 or 6 lunches, not a fixed portion count. Buy
what the line says.

`packs` on a top-up line is already `cel - qty`. Add that many packs; do not recompute it.

## 2. Attach to the user's real Chrome

Frisco's guest cart **silently fails** — add-to-cart appears to work, and the cart stays at 0,00 zł
in a `needPostcode` state. So confirm the session before adding forty things to nothing:

```bash
browse connect                    # attach to the user's real Chrome, already logged in
browse goto https://www.frisco.pl/
browse js "/Zaloguj/.test(document.body.innerText) ? 'GUEST' : 'logged in'"
```

If it reads `GUEST`, try `browse cookie-import-browser chrome --domain frisco.pl`. If that still
fails, `browse handoff "log in and set the delivery postcode"`, then `browse resume`. **Never
proceed on a guest session.**

## 3. For each line: search, choose, add

Search URLs — **percent-encode the query**:

```
Frisco:          https://www.frisco.pl/q,<urlencoded>/stn,searchResults
Kuchnie Świata:  https://sklep.kuchnieswiata.com.pl/search.php?text=<urlencoded>
```

Extract the genuine hits. **Real results carry `?context-cookie=` in their href; ad tiles never
do** — far more reliable than matching on the product name:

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
  return JSON.stringify(out.slice(0, 8));
})()
```

**Choosing the product — form first, price second:**

- **Right ingredient, right form.** Powder is not paste, dried is not fresh, thigh is not breast.
  The trap table below is not optional reading.
- **Mid-shelf.** Own-brand or mid-price is fine; do not default to the premium shelf, and do not
  grab the bottom shelf either.
- **The pack must cover the need**: `packs = ceil(line.amount / pack_size)`.
- **Long-life staples get the bigger value pack** — soy sauce, fish sauce, oil, vinegar, sugar,
  rice, pastes. Better zł/unit and it lasts many weeks. A 1 l soy sauce beats a 150 ml bottle even
  when this week needs 30 ml. Leftovers keep.
- **Fresh produce: the smallest unit that covers the need.** It spoils.
- **Fresh produce: require the `FRISCO FRESH` line** (or a named variety) and exclude
  `sok` / `mus` / `napój` / `dla dzieci` / `płyn` / `żel`.

Add to cart with **`.new-product-page__actions .cart-button_add`** — scoped to the product panel,
never the bare class, which matches every carousel tile on the page (see the notes). For a second
and further pack, click the stepper's plus directly:

```js
document.querySelectorAll('.new-product-page__actions .cart-button__button')[1].click()
```

**Verify every add by the cart total, before and after**, and require the delta to equal the
product's price:

```js
(document.body.innerText.match(/Mój koszyk\s*([\d ]+,\d\d)/) || [])[1]
```

Never assume a click landed. A silently-failing add looks exactly like a successful one.

## 4. Report, then stage

Report a table per shop: list line → product chosen → pack size → packs → price. Then the cart
subtotal per shop, and the plan's reference price for comparison. **Name every unfilled line and
why**, in the output — the user must not discover a gap at the cart.

Then write `data/cart_pending.json` (see `SCHEMA.md`), atomically. Read each product's **real pack
size off the shop** — Frisco shows the net amount on the tile ("320 g", "1 kg", "10 szt."). The
pantry must end up reflecting what was actually bought, not a catalogue guess.

Set the link that makes the whole system work:

- `lunch` items → `bought_against` is the **shopping-list ingredient name**, exactly as the list
  writes it. There is no ingredient registry; this recorded string is the only bridge from a recipe
  word to a real product, and both the next plan's diff and cook deduction depend on it.
- `pantry_topup` items → `pantry_item_id` is the existing `pantry.json` row's `id`, so record-cart
  increments that row instead of creating a duplicate.

Then verify you broke nothing:

```bash
git status --short data/pantry.json     # must be empty
python3 checks/run.py                   # check_cart_pending.py validates the staging
```

## 5. Stop

Tell the user the carts are ready to review. **They check out themselves.** Later, if they choose,
they run `/record-cart`. Do not run it, and do not offer to run it in the same breath — the two
steps are separate by design.

---

## Operational notes

Earned against the live shops. Each cost real time to discover.

**Frisco search**

- **Encode the query.** `q,mieso_mielone_wolowe` with underscores returns a page of pure ads and
  zero beef — it fails silently rather than erroring, which is the dangerous kind of wrong.
- **The same six ad tiles lead every query** regardless of what you searched: kiwi, Nałęczowianka
  water, Milka, Ben & Jerry's, turkey fillet, oranges. Never take the first tile.
- **`.product-box_holder` is a trap.** It matches only ad tiles, and their `innerText` is empty
  because they are lazy-rendered — a scraper built on it returns blanks and looks broken rather than
  wrong. Use the `context-cookie` href test.
- **Query wording changes everything.** Zero hits usually means your phrasing, not their stock:
  `oregano mielone`→0 but `oregano`→6; `imbir korzeń`→0 but `imbir`→6; `filet z uda kurczaka`→0 but
  `udziec z kurczaka`→6. Retry with a shorter, more generic term before concluding an item is
  unstocked.
- A product can be `chwilowo niedostępny` while still listed. Check before counting it as found.

**Product form traps** — the cheapest keyword match is often the wrong food:

| Wanted | What you get if careless |
|---|---|
| grated cheddar | slices (`w plastrach`) — the classic one |
| fresh cherry tomatoes | tinned (`MELISSA Pomidory koktajlowe 400 g`) |
| whole spice seed | ground (`mielony`), or the reverse |
| boneless thigh meat | bone-in `udziec` / `podudzie` / `ćwiartka` |
| pure ground beef | `wieprzowo-wołowe` mix, `metka`, tartare, burgers |
| plain yoghurt | flavoured, or a drinking version (`jogurt pitny`) |
| fresh produce | juice, purée, baby food, or household cleaner — `ogórek` has returned dish soap |

**Kuchnie Świata**

- **The cart lives at `basketedit.php`.** `basket.php` 404s.
- Add via `#projector_button_basket`. A single "Dodaj do koszyka" **can register late** — verify the
  header counter ("Listy zakupowe N   X zł") and **do not click again**, or you add duplicates.
- Each line has its own "Usuń z koszyka", and refs shift after every removal — re-snapshot between
  removals.
- They carry the Asian and Indian specialities Frisco lacks: TRS and Real Thai spices, doubanjiang,
  Chinkiang vinegar, coconut products.

**Things neither shop stocks** (as of 2026-07): whole Sichuan peppercorn — KŚ sells ground Japanese
sansho as "pieprz syczuański", a different plant; plain whole dried red chilli; Shaoxing rice wine —
dry sherry is the usual swap; fire-roasted tomatoes — nothing in Poland, price against plain
chopped. These arrive on the list's `unavailable` section already; do not go hunting for them again.

**Near-duplicate and repeated ingredient names are expected.** The list keeps each recipe's own
words, so one week can carry `garlic`, `garlic, minced` and `minced garlic` as three lines, and
chicken tikka carries `lemon` twice — 60 ml of juice and 60 g of wedges. They are one product in the
shop. Buy it **once**, at the summed amount, and stage **one item per actual purchase**: the primary
line in `bought_against`, the rest in `also_covers`. Staging it once per line would make record-cart
add the packs to the pantry two or three times over.

**The browse daemon wedges** occasionally, returning "No active page. Use browse goto first." for
every command including `status`. `browse disconnect` force-cleans it; then `goto` afresh.

**The main add button is NOT a bare `.cart-button_add`.** A Frisco product page carries ~26 of
those — every tile in the related-products carousels has one, and the first match is off-screen to
the right, so clicking it does nothing and the cart silently stays put. The real one is scoped to
the product panel:

```
.new-product-page__actions .cart-button_add
```

Diagnose a suspicious run by geometry, not by class: query every element whose text is
`Do koszyka` and keep the one inside the viewport below the fold (`y > 300`, `x < innerWidth`).
The carousel buttons cluster at one y with x values past the viewport width.

**The stepper's plus needs a direct `.click()`.** `browse click` on the plus selector is unreliable
— a `qty 2` line came back with one pack. Use
`document.querySelectorAll('.new-product-page__actions .cart-button__button')[1].click()`
(index 0 is minus, 1 is plus) and re-read the total after each press.

**Verify every add by the cart total, not by the click's return.** Read
`Mój koszyk\s*([\d ]+,\d\d)` from the header before and after; the delta must equal the product's
price. That is what caught the missing second garlic head, and 13 adds that never landed.

**`https://www.frisco.pl/koszyk` 404s.** The cart is a drawer: click the header's
`Mój koszyk` button and read the panel. Each entry ends with an `Usuń` line, which makes the panel
text easy to split into rows.
