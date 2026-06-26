#!/usr/bin/env python3
"""Create data/pantry.json (initial seed). Run once:
    python3 scripts/seed_pantry.py [--force]
Counts are in PIECES/PACKS (szt) like a shopping cart; the pack capacity (e.g. "1 l",
"200 g") is stored in `opakowanie` and shown next to the product name.
Seeds long-life STAPLES from ingredients.json (qty 0) and a starter EVERYDAY
(breakfast/dinner) list with a `cel` (target pack count). No `min` -- only `cel`.
Fresh lunch ingredients are NOT seeded (added later at cart-fill time)."""
import json, os, sys, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "pantry.json")
if os.path.exists(OUT) and "--force" not in sys.argv:
    print("pantry.json already exists -- use --force to overwrite."); sys.exit(0)

ing = json.load(open(os.path.join(ROOT, "data", "ingredients.json"), encoding="utf-8"))["ingredients"]

CAT_PL = {"asian_pantry":"Sosy i dodatki azjatyckie", "pantry":"Spiżarnia (sypkie, oleje)", "spice":"Przyprawy"}

def numfmt(x):
    s = f"{x:.1f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")

def packdesc(v, u):
    if u == "ml":
        return f"{numfmt(v/1000)} l" if v >= 1000 else f"{v} ml"
    if u == "g":
        return f"{numfmt(v/1000)} kg" if v >= 1000 else f"{v} g"
    if u == "szt":
        return f"{v} szt"
    return f"{v} {u}"

items = []
# --- staples from the lunch catalog (long-life only), counted in packs ---
for ref, c in ing.items():
    if c.get("category") in CAT_PL:
        items.append({
            "id": ref, "nazwa": c["name_pl"], "kategoria": CAT_PL[c["category"]],
            "opakowanie": packdesc(c["pack_size"], c["unit"]),
            "qty": 0, "typ": "trwałe", "cel": None, "ref": ref,
            "produkt_sklep": c.get("pid") or c.get("ks_id"), "sklep": c.get("shop"),
        })

# --- everyday breakfast/dinner starter list: (nazwa, kategoria, opakowanie, cel) ---
EVERYDAY = [
    ("Chleb",            "Pieczywo",             "bochenek", 2),
    ("Masło",            "Nabiał i jaja",        "200 g",    1),
    ("Ser żółty",        "Nabiał i jaja",        "300 g",    1),
    ("Szynka / wędlina", "Mięso i wędliny",      "200 g",    1),
    ("Jajka",            "Nabiał i jaja",        "10 szt",   1),
    ("Twaróg",           "Nabiał i jaja",        "250 g",    2),
    ("Jogurt naturalny", "Nabiał i jaja",        "150 g",    6),
    ("Płatki owsiane",   "Płatki śniadaniowe",   "500 g",    1),
    ("Mleko",            "Nabiał i jaja",        "1 l",      2),
    ("Orzechy",          "Orzechy i bakalie",    "200 g",    1),
    ("Banany",           "Owoce",                None,       6),
    ("Jabłka",           "Owoce",                None,       6),
    ("Miód",             "Do pieczywa (słodkie)","400 g",    1),
    ("Dżem",             "Do pieczywa (słodkie)","300 g",    1),
    ("Pomidor",          "Warzywa",              None,       5),
    ("Ogórek",           "Warzywa",              None,       3),
]
def slug(s):
    s = s.lower()
    for a,b in [("ą","a"),("ć","c"),("ę","e"),("ł","l"),("ń","n"),("ó","o"),("ś","s"),("ź","z"),("ż","z")]:
        s = s.replace(a,b)
    return "ev-" + re.sub(r"[^a-z0-9]+","-", s).strip("-")

for nazwa, kat, opak, cel in EVERYDAY:
    ref = "eggs" if nazwa == "Jajka" else None
    items.append({
        "id": slug(nazwa), "nazwa": nazwa, "kategoria": kat, "opakowanie": opak,
        "qty": cel, "typ": "śniadaniowo-kolacyjne", "cel": cel, "ref": ref,
        "produkt_sklep": (ing.get(ref) or {}).get("pid") if ref else None,
        "sklep": "frisco" if ref else None,
    })

ORDER = ["Pieczywo","Nabiał i jaja","Mięso i wędliny","Owoce","Warzywa",
         "Płatki śniadaniowe","Do pieczywa (słodkie)","Orzechy i bakalie",
         "Sosy i dodatki azjatyckie","Spiżarnia (sypkie, oleje)","Przyprawy"]

out = {"category_order": ORDER, "items": items, "updated_at": None}
json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
staples = sum(1 for i in items if i["typ"]=="trwałe")
every = sum(1 for i in items if i["typ"]=="śniadaniowo-kolacyjne")
print(f"Wrote {OUT}: {len(items)} items ({staples} trwałe, {every} śniadaniowo-kolacyjne)")
