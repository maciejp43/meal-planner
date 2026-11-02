"""Fixed seven-day food template. Pure calculations, no diary or weekly regeneration."""
import copy
import math
import re
import pantry_model
from collections import defaultdict
from urllib.parse import urlparse

# Stable USDA nutrient IDs and units, never positional CSV columns.
NUTRIENTS = [
    ('kcal', 'Energia', 'kcal', 1008, None),
    ('protein_g', 'Białko', 'g', 1003, None),
    ('carbs_g', 'Węglowodany', 'g', 1005, None),
    ('fat_g', 'Tłuszcz', 'g', 1004, None),
    ('fiber_g', 'Błonnik', 'g', 1079, 28),
    ('saturated_g', 'Kwasy tłuszczowe nasycone', 'g', 1258, 20),
    ('sodium_mg', 'Sód', 'mg', 1093, 2300),
    ('calcium_mg', 'Wapń', 'mg', 1087, 1300),
    ('iron_mg', 'Żelazo', 'mg', 1089, 18),
    ('magnesium_mg', 'Magnez', 'mg', 1090, 420),
    ('phosphorus_mg', 'Fosfor', 'mg', 1091, 1250),
    ('potassium_mg', 'Potas', 'mg', 1092, 4700),
    ('zinc_mg', 'Cynk', 'mg', 1095, 11),
    ('selenium_ug', 'Selen', 'µg', 1103, 55),
    ('iodine_ug', 'Jod', 'µg', 1100, 150),
    ('vitamin_a_ug', 'Witamina A (RAE)', 'µg', 1106, 900),
    ('vitamin_c_mg', 'Witamina C', 'mg', 1162, 90),
    ('vitamin_d_ug', 'Witamina D', 'µg', 1114, 20),
    ('vitamin_e_mg', 'Witamina E (alfa-tokoferol)', 'mg', 1109, 15),
    ('vitamin_k_ug', 'Witamina K', 'µg', 1185, 120),
    ('thiamin_mg', 'Witamina B1', 'mg', 1165, 1.2),
    ('riboflavin_mg', 'Witamina B2', 'mg', 1166, 1.3),
    ('niacin_mg', 'Niacyna (bez przeliczenia na NE)', 'mg', 1167, None),
    ('vitamin_b6_mg', 'Witamina B6', 'mg', 1175, 1.7),
    ('folate_ug', 'Foliany (DFE)', 'µg', 1190, 400),
    ('vitamin_b12_ug', 'Witamina B12', 'µg', 1178, 2.4),
    ('biotin_ug', 'Biotyna', 'µg', 1176, 30),
    ('pantothenic_mg', 'Kwas pantotenowy', 'mg', 1170, 5),
]
DAYS = ['Poniedziałek', 'Wtorek', 'Środa', 'Czwartek', 'Piątek', 'Sobota', 'Niedziela']
SLOTS = {'breakfast': 'Śniadanie', 'lunch': 'Obiad', 'dinner': 'Kolacja', 'snack': 'Shake', 'drink': 'Napój'}
DV_SOURCE = 'https://www.fda.gov/food/nutrition-facts-label/daily-value-nutrition-and-supplement-facts-labels'


class WeekError(ValueError):
    pass


def number(value, label, minimum=0, maximum=100000, integer=False):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not minimum <= value <= maximum
            or (integer and not isinstance(value, int))):
        raise WeekError(f'{label}: nieprawidłowa wartość.')
    return value


def string(value, label, max_length=2000):
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise WeekError(f'{label}: wpisz tekst (maks. {max_length} znaków).')


def validate(doc, foods):
    if not isinstance(doc, dict) or doc.get('schema_version') != 1:
        raise WeekError('Nieobsługiwany format tygodnia.')
    number(doc.get('revision'), 'Wersja', 0, integer=True)
    if doc.get('status') not in ('draft', 'approved'):
        raise WeekError('Nieprawidłowy status menu.')
    profile = doc.get('profile')
    if not isinstance(profile, dict):
        raise WeekError('Brak profilu.')
    for key in ('weight_kg', 'goal_kg'):
        number(profile.get(key), key, 1, 500)
    number(doc.get('target_kcal'), 'Cel kcal', 500, 10000)
    recipes = doc.get('recipes')
    if not isinstance(recipes, list) or not 1 <= len(recipes) <= 100:
        raise WeekError('Menu musi zawierać od 1 do 100 przepisów.')
    ids = set()
    for recipe in recipes:
        if not isinstance(recipe, dict):
            raise WeekError('Nieprawidłowy przepis.')
        rid = recipe.get('id')
        if not isinstance(rid, str) or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', rid) or rid in ids:
            raise WeekError('Identyfikatory przepisów muszą być unikalne.')
        ids.add(rid)
        string(recipe.get('name'), 'Nazwa', 150)
        if recipe.get('meal_type') not in (None, 'breakfast', 'snack', 'lunch', 'dinner', 'drink'):
            raise WeekError('Nieprawidłowy rodzaj przepisu.')
        if recipe.get('legacy_dish_id'):
            string(recipe['legacy_dish_id'], 'Obiad')
            continue
        draft = recipe.get('recipe_status') == 'draft'
        if draft:
            ingredients = recipe.get('ingredients')
            if not isinstance(ingredients, list) or not 1 <= len(ingredients) <= 100:
                raise WeekError('Szkic wymaga listy składników.')
            for ing in ingredients:
                if not isinstance(ing, dict):
                    raise WeekError('Nieprawidłowy składnik.')
                string(ing.get('name'), 'Składnik', 200)
                if ing.get('grams') is not None:
                    number(ing['grams'], 'Masa', 0.01, 100000)
                if ing.get('amount') is not None:
                    number(ing['amount'], 'Ilość', 0.01, 100000)
                    if ing.get('unit') not in ('g', 'ml', 'szt'):
                        raise WeekError('Nieprawidłowa jednostka składnika.')
                if ing.get('quantity_note') is not None:
                    string(ing['quantity_note'], 'Opis ilości', 300)
                if ing.get('choices') is not None:
                    if not isinstance(ing['choices'], list) or not 1 <= len(ing['choices']) <= 20:
                        raise WeekError('Nieprawidłowe zamienniki.')
                    for choice in ing['choices']:
                        string(choice, 'Zamiennik', 200)
                if ing.get('food_id') is not None and ing['food_id'] not in foods:
                    raise WeekError('Nieznane źródło składnika.')
            continue
        number(recipe.get('yield'), 'Liczba porcji', 1, 100, integer=True)
        number(recipe.get('active_min'), 'Czas pracy', 0, 1440)
        number(recipe.get('total_min'), 'Czas łączny', 0, 10080)
        steps = recipe.get('steps')
        if not isinstance(steps, list) or not steps:
            raise WeekError('Przepis wymaga instrukcji.')
        for step in steps:
            string(step, 'Krok')
        string(recipe.get('prep_note'), 'Przechowywanie')
        ingredients = recipe.get('ingredients')
        if not isinstance(ingredients, list) or not 1 <= len(ingredients) <= 100:
            raise WeekError('Przepis wymaga składników.')
        for ing in ingredients:
            if not isinstance(ing, dict):
                raise WeekError('Nieprawidłowy składnik.')
            string(ing.get('name'), 'Nazwa składnika', 200)
            number(ing.get('grams'), 'Masa jadalna w gramach', 0.01, 100000)
            if not isinstance(ing.get('food_id'), str) or ing['food_id'] not in foods:
                raise WeekError('Brak źródła wartości odżywczych składnika.')
            if ing.get('shop') not in (None, 'frisco', 'kuchnie_swiata'):
                raise WeekError('Nieprawidłowy sklep.')
    days = doc.get('days')
    if not isinstance(days, list) or len(days) != 7:
        raise WeekError('Plan musi zawierać dokładnie siedem dni.')
    for day in days:
        if not isinstance(day, list) or len(day) > 20:
            raise WeekError('Nieprawidłowa lista posiłków.')
        for entry in day:
            if (not isinstance(entry, dict) or not isinstance(entry.get('recipe_id'), str)
                    or entry['recipe_id'] not in ids):
                raise WeekError('Posiłek wskazuje nieistniejący przepis.')
            if not isinstance(entry.get('slot'), str) or entry['slot'] not in SLOTS:
                raise WeekError('Nieznany rodzaj posiłku.')
            number(entry.get('servings'), 'Porcje', 0.05, 20)
    for food in foods.values():
        source = food.get('source_url', '')
        parsed = urlparse(source)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username:
            raise WeekError('Źródło musi być adresem HTTP lub HTTPS.')
        for key, _, _, _, _ in NUTRIENTS:
            v = food.get('nutrients', {}).get(key)
            if v is not None:
                number(v, 'Wartość odżywcza')


def totals(parts):
    """Accumulate known contributions, preserving unknown counts even for empty days."""
    result = {}
    for key, *_ in NUTRIENTS:
        known = sum(p[key]['known'] for p in parts)
        missing = sum(p[key]['missing'] for p in parts) if parts else 1
        result[key] = {'known': known, 'missing': missing,
                       'value': known if missing == 0 else None}
    return result


def legacy_dish(recipe, menu):
    dish = next((d for d in (menu or {}).get('dishes', []) if d['id'] == recipe.get('legacy_dish_id')), None)
    if dish is None:
        raise WeekError('Brak oryginalnego przepisu obiadowego.')
    return dish


def recipe_nutrition(recipe, foods, servings=1, menu=None):
    if recipe.get('legacy_dish_id'):
        saved = legacy_dish(recipe, menu)['per_portion']
        return {key: {'known': saved.get(key, 0) * servings if saved.get(key) is not None else 0,
                      'missing': int(saved.get(key) is None),
                      'value': saved[key] * servings if saved.get(key) is not None else None}
                for key, *_ in NUTRIENTS}
    if recipe.get('recipe_status') == 'draft':
        return totals([])
    parts = []
    for ing in recipe['ingredients']:
        n = foods[ing['food_id']]['nutrients']
        factor = ing['grams'] / 100 / recipe['yield'] * servings
        parts.append({key: {'known': n.get(key, 0) * factor if n.get(key) is not None else 0,
                            'missing': int(n.get(key) is None)} for key, *_ in NUTRIENTS})
    return totals(parts)


def summarize(doc, foods, pantry, menu=None):
    validate(doc, foods)
    recipes = {r['id']: r for r in doc['recipes']}
    days, shopping, counts = [], {}, defaultdict(float)
    for i, entries in enumerate(doc['days']):
        meals = []
        for entry in entries:
            recipe = recipes[entry['recipe_id']]
            n = recipe_nutrition(recipe, foods, entry['servings'], menu)
            meals.append({**entry, 'name': recipe['name'], 'nutrition': n})
            counts[recipe['id']] += entry['servings']
            if recipe.get('legacy_dish_id'):
                dish = legacy_dish(recipe, menu)
                ingredients = [{'name': i['name'], 'amount': i.get('buy', {}).get('amount'),
                                'unit': i.get('buy', {}).get('unit', i.get('unit', 'g')), 'shop': i.get('shop')}
                               for c in dish['components'] for i in c['ingredients']]
                batch_yield = dish['portions']
            else:
                ingredients = [{'name': i['name'],
                                'amount': (i.get('amount', i.get('grams')) if recipe.get('recipe_status') == 'draft' else i['grams']),
                                'unit': i.get('unit', 'g') if recipe.get('recipe_status') == 'draft' else 'g',
                                'choices': i.get('choices'), 'shop': i.get('shop')} for i in recipe['ingredients']]
                batch_yield = recipe.get('yield') or 1
            for ing in ingredients:
                name = pantry_model.key_for(pantry, ing['name'])
                key = (name, ing['unit'])
                line = shopping.setdefault(key, {'name': name, 'unit': ing['unit'], 'shop': ing.get('shop'),
                                                  'amount': 0, 'missing': False})
                if ing.get('choices'):
                    line['choice_required'] = True
                if ing['amount'] is None or ing.get('choices'):
                    line['missing'] = True
                if ing['amount'] is not None:
                    line['amount'] += ing['amount'] / batch_yield * entry['servings']
        occupied = {e['slot'] for e in entries}
        days.append({'name': DAYS[i], 'meals': meals,
                     'complete_schedule': all(s in occupied for s in ('breakfast', 'lunch', 'dinner')),
                     'nutrition': totals([m['nutrition'] for m in meals])})
    week = totals([d['nutrition'] for d in days])
    average = {k: {**v, 'known': v['known'] / 7,
                   'value': v['value'] / 7 if v['value'] is not None else None} for k, v in week.items()}
    minimums = pantry_model.minimums(pantry)
    for (name, unit), amount in minimums.items():
        shopping.setdefault((name, unit), {'name': name, 'unit': unit, 'shop': None, 'amount': 0, 'missing': False})
    stock = pantry_model.stock(pantry)
    incomplete_names = {l['name'] for l in shopping.values() if l['missing']}
    lines = []
    for line in sorted(shopping.values(), key=lambda l: (l['name'], l['unit'])):
        need = line['amount']
        key = (line['name'], line['unit'])
        covered = min(need, stock.get(key, 0))
        stock[key] = stock.get(key, 0) - covered
        missing = line['name'] in incomplete_names
        minimum = minimums.get(key, 0)
        minimum_shortage = max(0, minimum - (stock.get(key, 0) + covered))
        buy = max(need, minimum) - (stock.get(key, 0) + covered)
        lines.append({**line, 'known_amount': round(need, 2), 'missing': missing,
                      'amount': None if missing else round(need, 2), 'covered': round(covered, 2),
                      'buy': None if missing else round(max(0, buy), 2),
                      'minimum': minimum or None, 'minimum_shortage': round(minimum_shortage, 2),
                      'buy_self': pantry_model.buy_self(pantry, line['name']),
                      'availability_verified': line['shop'] is not None})
    return {'days': days, 'week': week, 'average': average,
            'recipes': {rid: recipe_nutrition(r, foods, menu=menu) for rid, r in recipes.items()},
            'prep': [{'recipe_id': rid, 'name': recipes[rid]['name'], 'servings': count,
                      'batch_yield': recipes[rid].get('yield'), 'batches': count / recipes[rid]['yield'] if recipes[rid].get('yield') else None}
                     for rid, count in counts.items()],
            'shopping': lines, 'replenishment': pantry_model.replenishment(pantry),
            'unlinked_pantry': [i['name'] for i in pantry.get('items', []) if not i.get('bought_against') and i.get('qty', 0) > 0],
            'complete_schedule': all(d['complete_schedule'] for d in days)}


def with_lunch_plan(doc, plan):
    """Replace only lunch slots when the existing lunch selector is used."""
    result = copy.deepcopy(doc)
    ids = {r.get('legacy_dish_id'): r['id'] for r in doc['recipes'] if r.get('legacy_dish_id')}
    if not ids:
        return result
    for day in result['days']:
        day[:] = [e for e in day if e['slot'] != 'lunch']
    day_index = 0
    for dish in plan['dishes']:
        if dish['id'] not in ids:
            result['recipes'].append({'id': dish['id'], 'name': dish['name'], 'meal_type': 'lunch',
                                      'legacy_dish_id': dish['id'], 'yield': dish['portions']})
            ids[dish['id']] = dish['id']
        for _ in range(dish['portions']):
            if day_index >= 7:
                raise WeekError('Za dużo obiadów na siedem dni.')
            result['days'][day_index].insert(1, {'slot':'lunch','recipe_id':ids[dish['id']],'servings':1})
            day_index += 1
    result.update(status='draft', approved_at=None, revision=doc['revision'] + 1)
    return result


def edited(current, proposed, foods):
    validate(proposed, foods)
    if proposed['revision'] != current['revision']:
        raise WeekError('Plan został zmieniony w innym oknie. Odśwież stronę przed zapisem.')
    result = copy.deepcopy(proposed)
    result['status'] = 'draft'
    result['approved_at'] = None
    result['revision'] = current['revision'] + 1
    return result


def metadata():
    return [{'key': k, 'label': label, 'unit': unit, 'daily_value': dv,
             'upper_reference': k in ('sodium_mg', 'saturated_g')} for k, label, unit, _, dv in NUTRIENTS]


def cart_list(doc, foods, pantry, menu=None):
    """Read-only handoff to fill-cart; the legacy key 'lunch' now covers all meals."""
    from datetime import date
    if doc['status'] != 'approved':
        raise WeekError('Najpierw zatwierdź nowe menu w aplikacji.')
    summary = summarize(doc, foods, pantry, menu)
    if any(l['buy'] is None for l in summary['shopping']) or not summary['complete_schedule'] or any(d['nutrition']['kcal']['value'] is None for d in summary['days']):
        raise WeekError('Uzupełnij cały tydzień i jego wartości energetyczne przed zakupami.')
    return {'date': date.today().isoformat(), 'week_revision': doc['revision'],
            'shopping_list': {
                'lunch': [{'name': l['name'], 'amount': l['buy'], 'unit': l['unit'],
                           'shop': l['shop'], 'availability_verified': l['availability_verified']}
                          for l in summary['shopping'] if l['buy'] > 0 and not l['buy_self']],
                'personal': [l for l in summary['shopping'] if l['buy'] > 0 and l['buy_self']],
                'pantry_topup': [], 'unavailable': [],
                'covered': [{'name': l['name'], 'amount': l['amount'], 'unit': l['unit'], 'shop': l['shop']}
                            for l in summary['shopping'] if l['buy'] == 0]},
            'unlinked_pantry': summary['unlinked_pantry']}


if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--shopping', action='store_true', help='print approved cart handoff; never writes')
    args = parser.parse_args()
    data = Path(__file__).resolve().parent.parent / 'data'
    def read(name):
        return json.loads((data / name).read_text(encoding='utf-8'))
    try:
        doc, foods, pantry = read('week.json'), read('nutrition_foods.json')['foods'], read('pantry.json')
        result = cart_list(doc, foods, pantry, read('menu.json')) if args.shopping else summarize(doc, foods, pantry, read('menu.json'))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except WeekError as exc:
        parser.exit(1, str(exc) + '\n')
