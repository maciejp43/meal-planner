#!/usr/bin/env python3
"""Weekly lunch planner.
Picks 3 lunches (= 6 portions = 6 weekday lunches) from the menu, optimised for
nutrition + variety, then builds a COMPLETE shopping list by diffing against the
pantry and folding in breakfast/dinner restock. Writes data/plan.json.

Usage:
  python3 scripts/plan.py                 # generate a fresh plan
  python3 scripts/plan.py --reroll N      # pick the N-th best combo (rotate)
  python3 scripts/plan.py --include id,id # force-include dish ids
  python3 scripts/plan.py --seed S        # tie-break seed
Nutrition target (lunch ~= 1/3 of day, lean bulk): ~1000 kcal & >=50 g protein.
"""
import json, os, math, argparse, datetime, itertools, random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def load(p): return json.load(open(os.path.join(ROOT, p), encoding="utf-8"))

KCAL_TARGET = 1000          # per lunch
PROTEIN_TARGET = 50         # g per lunch
MICRO_PROTEINS = {"fish", "prawn", "seafood", "tofu"}  # variety proxy for micros

def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reroll", type=int, default=0)
    ap.add_argument("--include", default="")
    ap.add_argument("--seed", type=int, default=0)
    return ap.parse_args()

def recent_dish_ids(n=2):
    hist_dir = os.path.join(ROOT, "data", "plans")
    if not os.path.isdir(hist_dir): return set()
    today = datetime.date.today().isoformat()
    files = sorted(f for f in os.listdir(hist_dir) if f.endswith(".json") and f[:-5] < today)
    ids = set()
    for f in files[-n:]:
        try:
            for d in json.load(open(os.path.join(hist_dir, f), encoding="utf-8")).get("dishes", []):
                ids.add(d["id"])
        except Exception: pass
    return ids

def score_combo(combo, recent):
    cuisines = {d["cuisine"] for d in combo}
    proteins = {d["protein"] for d in combo}
    n = [d["nutrition_per_portion"] for d in combo]
    avgk = sum(x["kcal"] for x in n) / len(n)
    avgp = sum(x["protein_g"] for x in n) / len(n)
    s = 0.0
    # nutrition (averaged over the week's lunches) -- dominant for a lean bulk
    s += min(avgp, 55) * 1.6                                # reward protein
    if avgp < 48: s -= 25                                   # under protein target
    s -= abs(avgk - KCAL_TARGET) / 6.0                      # keep avg kcal near target
    if avgk < 900: s -= (900 - avgk) / 3.0                  # extra push against low-cal (bulk)
    for d in combo:
        if d["nutrition_per_portion"]["protein_g"] < 38: s -= 12  # no single weak-protein lunch
        r = d.get("rating")
        if r:
            s += (r - 6) * 2                               # favour your higher-rated dishes
            if r <= 4: s -= 25
    s += 10 * len(cuisines)                                 # cuisine variety
    s += 10 * len(proteins)                                 # protein variety
    if proteins & MICRO_PROTEINS: s += 8                    # at least one fish/seafood/tofu (micro variety)
    longs = sum(1 for d in combo if d["prep_time_min"] > 90)
    s -= 10 * max(0, longs - 1)                             # avoid >1 long cook
    s -= 6 * sum(1 for d in combo if d["prep_time_min"] >= 150)  # gently avoid 3h dishes
    if any(d["id"] in recent for d in combo): s -= 40       # rotate vs recent weeks
    return s

def gates(combo):
    n = [d["nutrition_per_portion"] for d in combo]
    avgk = sum(x["kcal"] for x in n) / len(n)
    avgp = sum(x["protein_g"] for x in n) / len(n)
    passes = (850 <= avgk <= 1200) and (avgp >= 48)
    micro = bool({d["protein"] for d in combo} & MICRO_PROTEINS)
    return passes, micro

def combo_key(combo, recent):
    # tier: nutrition-valid + micro variety > nutrition-valid > rest; score within tier
    passes, micro = gates(combo)
    tier = (200000 if (passes and micro) else 0) + (100000 if passes else 0)
    return tier + score_combo(combo, recent)

def pick_dishes(menu, args):
    dishes = [d for d in menu["dishes"] if d.get("status") == "complete"]
    forced = [i for i in args.include.split(",") if i]
    forced_dishes = [d for d in dishes if d["id"] in forced]
    pool = [d for d in dishes if d.get("reheat", 0) >= 2]   # must reheat well (eaten over 2 days)
    recent = recent_dish_ids()
    k = 3 - len(forced_dishes)
    cand = [d for d in pool if d["id"] not in forced]
    combos = []
    for c in itertools.combinations(cand, k):
        combo = forced_dishes + list(c)
        if len({d["protein"] for d in combo}) < 2:         # require >=2 distinct proteins
            continue
        combos.append((combo_key(combo, recent), combo))
    if not combos:                                          # fallback: drop the protein constraint
        for c in itertools.combinations(cand, k):
            combo = forced_dishes + list(c)
            combos.append((combo_key(combo, recent), combo))
    combos.sort(key=lambda x: x[0], reverse=True)
    # tie-break / rotation: small random shuffle among near-top, then take reroll index
    rnd = random.Random(args.seed or 0)
    top = combos[:max(8, args.reroll + 1)]
    rnd.shuffle(top)
    idx = min(args.reroll, len(top) - 1)
    return top[idx][1]

def build(menu, ing, pantry, dishes):
    cat = ing["ingredients"]
    # --- lunch ingredient needs (each recipe is 2 portions already) ---
    needs = {}
    for d in dishes:
        for it in d["ingredients"]:
            needs[it["ref"]] = needs.get(it["ref"], 0) + it["qty"]
    # --- what the pantry already has (qty is packs; convert to base amount) ---
    have = {}
    for it in pantry["items"]:
        ref = it.get("ref")
        if ref and ref in cat:
            have[ref] = have.get(ref, 0) + it["qty"] * cat[ref]["pack_size"]
    # --- buy list for lunch ingredients (fresh = have 0 -> buy all; staples = shortfall) ---
    buy = []
    for ref, need in needs.items():
        c = cat[ref]
        h = have.get(ref, 0)
        short = max(0, need - h)
        packs = math.ceil(short / c["pack_size"]) if short > 1e-9 else 0
        line = {
            "ref": ref, "nazwa": c["name_pl"], "kategoria": c["category"],
            "need": round(need, 2), "have": round(h, 2), "unit": c["unit"],
            "pack_size": c["pack_size"], "packs": packs,
            "pack_price_pln": c["pack_price_pln"], "line_pln": round(packs * c["pack_price_pln"], 2),
            "shop": c["shop"], "produkt": c["product"], "brand": c["brand"],
            "pid": c.get("pid"), "ks_id": c.get("ks_id"), "url": c.get("url"),
            "source": "obiad",
        }
        if packs > 0:
            buy.append(line)
    # --- breakfast/dinner restock (only everyday items below target) ---
    for it in pantry["items"]:
        if it.get("typ") == "śniadaniowo-kolacyjne" and it.get("cel") is not None and it["qty"] < it["cel"]:
            need_packs = it["cel"] - it["qty"]
            ref = it.get("ref")
            c = cat.get(ref) if ref else None
            buy.append({
                "ref": ref, "nazwa": it["nazwa"], "kategoria": it["kategoria"],
                "opakowanie": it.get("opakowanie"),
                "packs": need_packs,
                "pack_price_pln": c["pack_price_pln"] if c else None,
                "line_pln": round(need_packs * c["pack_price_pln"], 2) if c else None,
                "shop": (c["shop"] if c else (it.get("sklep") or "ręcznie")),
                "produkt": c["product"] if c else it["nazwa"],
                "brand": c["brand"] if c else None,
                "pid": (c.get("pid") if c else it.get("produkt_sklep")),
                "ks_id": c.get("ks_id") if c else None,
                "url": c.get("url") if c else None,
                "source": "śniadania/kolacje",
            })
    # --- group by shop ---
    shops = {"frisco": [], "kuchnie_swiata": [], "ręcznie": []}
    for b in buy:
        shops.setdefault(b["shop"], []).append(b)
    # --- nutrition (per-lunch average; each dish eaten twice) ---
    n = [d["nutrition_per_portion"] for d in dishes]
    avg = {k: round(sum(x[k] for x in n) / len(n)) for k in ["kcal", "protein_g", "carbs_g", "fat_g"]}
    # --- completeness check: every lunch ingredient is have-or-buy ---
    bought_or_have = {b["ref"] for b in buy if b.get("ref")} | set(have)
    missing = [r for r in needs if r not in cat]
    uncovered = [r for r in needs if needs[r] > have.get(r, 0) and r not in {b["ref"] for b in buy if b.get("ref")}]

    total = round(sum((b.get("line_pln") or 0) for b in buy), 2)
    plan = {
        "created": datetime.date.today().isoformat(),
        "days": 6, "portions": 6,
        "dishes": [{
            "id": d["id"], "name": d["name"], "name_en": d.get("name_en"),
            "cuisine": d["cuisine"], "protein": d["protein"], "reheat": d["reheat"],
            "prep_time_min": d["prep_time_min"], "rating": d.get("rating"),
            "photo": d.get("photo"), "recipe_link": d.get("recipe_link"),
            "nutrition_per_portion": d["nutrition_per_portion"],
            "price_per_portion_pln": d["price"]["per_portion_pln"],
        } for d in dishes],
        "nutrition": {
            "per_lunch_avg": avg,
            "target": {"kcal": KCAL_TARGET, "protein_g": PROTEIN_TARGET},
            "protein_ok": avg["protein_g"] >= PROTEIN_TARGET - 3,
            "kcal_ok": 850 <= avg["kcal"] <= 1200,
            "cuisines": sorted({d["cuisine"] for d in dishes}),
            "proteins": sorted({d["protein"] for d in dishes}),
            "has_micro_variety": bool({d["protein"] for d in dishes} & MICRO_PROTEINS),
        },
        "shopping": shops,
        "totals": {
            "shopping_pln": total,
            "lunch_cost_pln": round(sum(d["price"]["per_portion_pln"] * 2 for d in dishes), 2),
            "items_to_buy": len(buy),
        },
        "completeness": {
            "all_ingredients_in_catalog": not missing,
            "missing_refs": missing,
            "uncovered_ingredients": uncovered,
            "ok": (not missing and not uncovered),
        },
        "availability_checked": False,
    }
    return plan

def report(plan):
    print(f"\n=== PLAN na 6 dni ({plan['created']}) ===")
    for d in plan["dishes"]:
        n = d["nutrition_per_portion"]
        print(f"  • {d['name']:22s} {d['cuisine']:9s} {d['protein']:8s} "
              f"{n['kcal']:>4} kcal  {n['protein_g']:>3} g białka  {d['prep_time_min']:>3} min  "
              f"{d['price_per_portion_pln']:>5.2f} zł/porcja")
    nu = plan["nutrition"]; a = nu["per_lunch_avg"]
    print(f"\n  Nutrition / lunch (śr.): {a['kcal']} kcal | {a['protein_g']} g B | {a['carbs_g']} g W | {a['fat_g']} g T")
    print(f"    cel: {nu['target']['kcal']} kcal, >= {nu['target']['protein_g']} g białka  "
          f"-> kcal {'OK' if nu['kcal_ok'] else 'UWAGA'}, białko {'OK' if nu['protein_ok'] else 'UWAGA'}")
    print(f"    różnorodność: kuchnie {nu['cuisines']}, białka {nu['proteins']}, "
          f"mikro-różnorodność (ryba/owoce morza/tofu): {'tak' if nu['has_micro_variety'] else 'NIE'}")
    print(f"\n  Lista zakupów ({plan['totals']['items_to_buy']} pozycji, ~{plan['totals']['shopping_pln']:.2f} zł):")
    for shop, items in plan["shopping"].items():
        if not items: continue
        print(f"   [{shop}]")
        for b in items:
            price = f"{b['line_pln']:.2f} zł" if b.get("line_pln") is not None else "—"
            cap = b.get("opakowanie") or (f"{b['pack_size']} {b['unit']}" if b.get("pack_size") else "")
            print(f"      {b['packs']:>2}× {b['nazwa']} ({cap})  {price}  [{b['source']}]")
    c = plan["completeness"]
    print(f"\n  Kompletność: {'OK — wszystkie składniki pokryte' if c['ok'] else 'PROBLEM: '+str(c)}")

def save_plan(plan):
    json.dump(plan, open(os.path.join(ROOT, "data", "plan.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    hist_dir = os.path.join(ROOT, "data", "plans"); os.makedirs(hist_dir, exist_ok=True)
    json.dump(plan, open(os.path.join(hist_dir, plan["created"] + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

def make_plan(dish_ids):
    """Rebuild the plan for an explicit, ordered list of dish ids (used by the swap UI)."""
    menu = load("data/menu.json"); ing = load("data/ingredients.json"); pantry = load("data/pantry.json")
    by_id = {d["id"]: d for d in menu["dishes"]}
    dishes = [by_id[i] for i in dish_ids if i in by_id]
    if len(dishes) != 3:
        raise ValueError("need exactly 3 valid dish ids, got: " + str(dish_ids))
    plan = build(menu, ing, pantry, dishes)
    save_plan(plan)
    return plan

def plan_with(keep_ids=(), avoid_ids=()):
    """Rebuild a plan keeping `keep_ids`, auto-picking the rest (best by score),
    avoiding `avoid_ids` (e.g. dishes you already rejected). Used by the interactive swap loop."""
    menu = load("data/menu.json"); ing = load("data/ingredients.json"); pantry = load("data/pantry.json")
    by_id = {d["id"]: d for d in menu["dishes"] if d.get("status") == "complete"}
    forced = [by_id[i] for i in keep_ids if i in by_id]
    recent = recent_dish_ids()
    k = 3 - len(forced)
    if k <= 0:
        chosen = forced[:3]
    else:
        avoid = set(avoid_ids) | set(keep_ids)
        cand = [d for d in by_id.values() if d.get("reheat", 0) >= 2 and d["id"] not in avoid]
        combos = []
        for c in itertools.combinations(cand, k):
            combo = forced + list(c)
            if len({d["protein"] for d in combo}) < 2:
                continue
            combos.append((combo_key(combo, recent), combo))
        if not combos:
            for c in itertools.combinations(cand, k):
                combo = forced + list(c)
                combos.append((combo_key(combo, recent), combo))
        combos.sort(key=lambda x: x[0], reverse=True)
        chosen = combos[0][1]
    plan = build(menu, ing, pantry, chosen)
    save_plan(plan)
    return plan

def cook_dish(dish_id, undo=False):
    """Mark a plan dish cooked (or undo) and deduct/refund its ingredients from the pantry.
    Pantry counts whole packs; we track `used` (amount consumed from the open pack) and
    only decrement a pack when it's fully used. Returns updated pantry + plan."""
    menu = load("data/menu.json"); cat = load("data/ingredients.json")["ingredients"]
    pantry_path = os.path.join(ROOT, "data", "pantry.json")
    plan_path = os.path.join(ROOT, "data", "plan.json")
    pantry = json.load(open(pantry_path, encoding="utf-8"))
    dish = next((d for d in menu["dishes"] if d["id"] == dish_id), None)
    if not dish:
        raise ValueError("unknown dish " + str(dish_id))
    by_ref = {}
    for it in pantry["items"]:
        if it.get("ref"):
            by_ref.setdefault(it["ref"], it)
    sign = -1 if undo else 1
    changed = []
    for ing_it in dish.get("ingredients", []):
        ref = ing_it["ref"]; pit = by_ref.get(ref)
        if not pit or ref not in cat:
            continue
        ps = cat[ref]["pack_size"]
        pit["used"] = pit.get("used", 0) + sign * ing_it["qty"]
        if not undo:
            while pit["used"] >= ps - 1e-9 and pit["qty"] > 0:
                pit["qty"] -= 1; pit["used"] -= ps
            if pit["qty"] <= 0:
                pit["qty"] = 0
                if pit["used"] > 0: pit["used"] = 0   # ran out (had less than the recipe needs)
        else:
            while pit["used"] < -1e-9:
                pit["qty"] += 1; pit["used"] += ps
            if pit["used"] < 0: pit["used"] = 0
        pit["used"] = round(pit["used"], 2)
        changed.append(pit["nazwa"])
    tmp = pantry_path + ".tmp"
    json.dump(pantry, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    os.replace(tmp, pantry_path)
    plan = None
    if os.path.exists(plan_path):
        plan = json.load(open(plan_path, encoding="utf-8"))
        for d in plan.get("dishes", []):
            if d["id"] == dish_id:
                d["cooked"] = (not undo)
        json.dump(plan, open(plan_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return {"pantry": pantry, "plan": plan, "changed": changed}

if __name__ == "__main__":
    args = parse_args()
    menu = load("data/menu.json"); ing = load("data/ingredients.json"); pantry = load("data/pantry.json")
    dishes = pick_dishes(menu, args)
    plan = build(menu, ing, pantry, dishes)
    save_plan(plan)
    report(plan)
    print(f"\n  Zapisano do data/plan.json (+ historia data/plans/{plan['created']}.json)")
