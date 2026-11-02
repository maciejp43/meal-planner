"""Owner-scoped agent operations. Pure document transformations inside one DB transaction."""
import copy
import hashlib
import json
import math
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import pantry_model as P

ROOT = Path(__file__).resolve().parent.parent
STATE = 'agent_state.json'
INSTRUCTIONS = ROOT / 'docs' / 'AGENT_INSTRUCTIONS.md'
API_REVISION = '1'
UNITS = ('g', 'ml', 'szt')


class Error(Exception):
    def __init__(self, code, message, status=400, details=None, ask_user=False):
        super().__init__(message)
        self.status = status
        self.payload = dict(error=message, code=code, details=details, ask_user=ask_user)


def fail(code, message, status=400, details=None, ask_user=False):
    raise Error(code, message, status, details, ask_user)


def text(value, label='tekst', limit=200):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        fail('invalid_input', f'Nieprawidłowe pole: {label}.')
    return value.strip()


def number(value, label='ilość', minimum=0, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not minimum <= value <= 1000000 or (integer and value != int(value)):
        fail('invalid_input', f'Nieprawidłowe pole: {label}.')
    return value


def iso_day(value):
    text(value, 'data', 10)
    try:
        if date.fromisoformat(value).isoformat() != value: raise ValueError()
    except ValueError: fail('invalid_date', 'Podaj datę YYYY-MM-DD.')
    return value


def today():
    return datetime.now(ZoneInfo('Europe/Warsaw')).date().isoformat()


def timestamp():
    return datetime.now(ZoneInfo('Europe/Warsaw')).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()).hexdigest()


def state(docs):
    return docs.get(STATE, {'plans': {}, 'orders': {}, 'batches': {}, 'events': [], 'requests': {}})


def version(docs):
    return digest({k: docs.get(k) for k in ('week.json', 'menu.json', 'pantry.json', STATE)})


def instructions_version():
    return hashlib.sha256((API_REVISION + INSTRUCTIONS.read_text() + json.dumps(contract(), sort_keys=True)).encode()).hexdigest()[:20]


def recipe(docs, rid):
    r = next((r for r in docs['week.json']['recipes'] if r['id'] == rid), None)
    if not r: fail('not_found', 'Nie znaleziono przepisu.', 404)
    if r.get('legacy_dish_id'):
        d = next(d for d in docs['menu.json']['dishes'] if d['id'] == r['legacy_dish_id'])
        ingredients = [dict(name=i['name'], amount=i.get('buy', {}).get('amount'), unit=i.get('buy', {}).get('unit'), shop=i.get('shop')) for c in d['components'] for i in c['ingredients']]
        return dict(id=r['id'], name=r['name'], meal_type=r['meal_type'], servings_per_recipe=d['portions'], ingredients=ingredients, instructions=d.get('steps', d.get('components')), source=d.get('source'))
    return dict(id=r['id'], name=r['name'], meal_type=r.get('meal_type'), servings_per_recipe=r.get('yield'),
                ingredients=[{**i, 'amount': i.get('amount', i.get('grams')), 'unit': i.get('unit', 'g')} for i in r['ingredients']],
                instructions=r.get('steps', []), note=r.get('prep_note'), draft=r.get('recipe_status') == 'draft')


def meals(docs):
    result = []
    for r in docs['week.json']['recipes']:
        d = recipe(docs, r['id'])
        result.append(dict(id=d['id'], name=d['name'], meal_type=d['meal_type'], servings_per_recipe=d['servings_per_recipe'], quantities_complete=bool(d['servings_per_recipe']) and all(i.get('amount') is not None and i.get('unit') in UNITS for i in d['ingredients']), choices_required=any(i.get('choices') for i in d['ingredients'])))
    return result


def entry(docs, raw):
    if not isinstance(raw, dict): fail('invalid_input', 'Nieprawidłowy posiłek.')
    eid = text(raw.get('id'), 'id posiłku', 100)
    rid = text(raw.get('recipe_id'), 'recipe_id', 150)
    recipe(docs, rid)
    choices = raw.get('choices', {})
    if not isinstance(choices, dict): fail('invalid_input', 'choices musi być obiektem.')
    allowed = {i['name']: i['choices'] for i in recipe(docs, rid)['ingredients'] if i.get('choices')}
    for k, v in choices.items():
        if k not in allowed or v not in allowed[k]: fail('invalid_choice', 'Zamiennik nie jest dopuszczony w przepisie.', details={'ingredient': k, 'allowed': allowed.get(k)}, ask_user=True)
    result = dict(id=eid, date=iso_day(raw.get('date')), slot=text(raw.get('slot'), 'rodzaj posiłku', 60), recipe_id=rid, servings=number(raw.get('servings'), 'porcje', .01), choices=copy.deepcopy(choices))
    amounts = raw.get('ingredient_amounts', {})
    if not isinstance(amounts, dict): fail('invalid_input', 'ingredient_amounts musi być obiektem.')
    if amounts or raw.get('recipe_servings') is not None:
        if raw.get('quantities_confirmed_by_user') is not True:
            fail('confirmation_required', 'Najpierw ustal ilości z użytkownikiem.', ask_user=True)
        ingredients = {i['name']: i for i in recipe(docs, rid)['ingredients']}
        for name, value in amounts.items():
            if name not in ingredients or not isinstance(value, dict): fail('unknown_ingredient', 'Korekta ilości musi dotyczyć składnika z przepisu.', ask_user=True)
            number(value.get('amount'), 'ilość składnika', .001)
            if value.get('unit') not in UNITS: fail('unit_mismatch', 'Podaj g, ml lub szt.', ask_user=True)
            original = ingredients[name]
            if original.get('amount') is not None and value['unit'] != original['unit']:
                fail('unit_mismatch', 'Nie zmieniaj jednostki znanej ilości bez przeliczenia przepisu.', ask_user=True)
        result['ingredient_amounts'] = {name: {'amount': value['amount'], 'unit': value['unit']} for name,value in amounts.items()}
        result['quantities_confirmed_by_user'] = True
        if raw.get('recipe_servings') is not None:
            result['recipe_servings'] = number(raw['recipe_servings'], 'liczba porcji przepisu', .01)
    if raw.get('source_batch_id'):
        bid = text(raw['source_batch_id'], 'source_batch_id', 100)
        batch = state(docs)['batches'].get(bid)
        if not batch or batch['recipe_id'] != rid: fail('invalid_batch', 'Wybierz istniejącą partię tego dania.', ask_user=True)
        result['source_batch_id'] = bid
    return result


def plan(docs, raw):
    if not isinstance(raw, dict) or not isinstance(raw.get('entries'), list) or len(raw['entries']) > 1000:
        fail('invalid_plan', 'Plan wymaga listy entries (maks. 1000 posiłków).')
    entries = [entry(docs, e) for e in raw['entries']]
    if len({e['id'] for e in entries}) != len(entries): fail('duplicate_entry', 'Identyfikatory posiłków muszą być unikalne.')
    return dict(id=text(raw.get('id'), 'id planu', 100), name=text(raw.get('name'), 'nazwa planu', 200), entries=entries)


def requirements(docs, e):
    r = recipe(docs, e['recipe_id']); lines = []; blockers = []
    recipe_servings = e.get('recipe_servings', r['servings_per_recipe'])
    if not recipe_servings:
        return [], [dict(code='missing_yield', recipe_id=r['id'], entry_id=e['id'], question=f"Na ile porcji jest przepis {r['name']}?")]
    for original in r['ingredients']:
        i = {**original, **e.get('ingredient_amounts', {}).get(original['name'], {})}
        name = i['name']; amount = i.get('amount'); unit = i.get('unit')
        if i.get('choices'):
            name = e.get('choices', {}).get(name)
            if not name:
                blockers.append(dict(code='choose_ingredient', recipe_id=r['id'], entry_id=e['id'], ingredient=i['name'], choices=i['choices'], question='Który składnik wybierasz?'))
                continue
        name = P.key_for(docs['pantry.json'], name)
        if amount is None or unit not in UNITS:
            blockers.append(dict(code='missing_quantity', recipe_id=r['id'], entry_id=e['id'], ingredient=name, unit=unit, question=f'Jaką ilość składnika {name} zawiera przepis?'))
            lines.append(dict(name=name, unit=unit if unit in UNITS else None, amount=None))
            continue
        lines.append(dict(name=name, unit=unit, amount=amount / recipe_servings * e['servings']))
    return lines, blockers


def shopping(docs, proposed):
    p = plan(docs, proposed); pantry = docs['pantry.json']; s = state(docs)
    need = {}; unknown = set(); blockers = []; batches = {k: v['remaining_servings'] for k, v in s['batches'].items()}
    persisted = s['plans'].get(p['id'], {})
    for e in p['entries']:
        previous = next((x for x in persisted.get('entries', []) if x['id'] == e['id']), None)
        if previous and previous.get('status') in ('cooked', 'eaten'):
            # Do not trust client status flags or allow a changed meal to inherit completion.
            if any(previous.get(k) != e.get(k) for k in ('recipe_id', 'servings', 'date', 'choices', 'source_batch_id', 'ingredient_amounts', 'recipe_servings')):
                fail('completed_entry_changed', 'Ugotowanego posiłku nie można zastąpić bez cofnięcia zdarzenia.', 409, ask_user=True)
            continue
        if e.get('source_batch_id'):
            bid = e['source_batch_id']; left = batches.get(bid, 0)
            if left < e['servings']: blockers.append(dict(code='batch_shortage', entry_id=e['id'], available=left, requested=e['servings'], question='Brakuje gotowych porcji. Zmienić plan czy ugotować nowe?'))
            else: batches[bid] -= e['servings']
            continue
        lines, issues = requirements(docs, e); blockers.extend(issues)
        for line in lines:
            key = (line['name'], line['unit']); need.setdefault(key, 0)
            if line['amount'] is None: unknown.add(line['name'])
            else: need[key] += line['amount']
    minimums = P.minimums(pantry)
    for key in minimums: need.setdefault(key, 0)
    stock = P.stock(pantry); pending = {}
    for order in s['orders'].values():
        if order['status'] != 'pending': continue
        for i in order['items']:
            key = (P.key_for(pantry, i['ingredient']), i['pack_unit'])
            pending[key] = pending.get(key, 0) + i['pack_size'] * i['packs']
    online = []; personal = []; covered = []
    for (name, unit), amount in sorted(need.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        key = (name, unit)
        line = dict(ingredient=name, unit=unit, required=round(amount, 4), minimum=minimums.get(key, 0), on_hand=round(stock.get(key, 0), 4), pending=round(pending.get(key, 0), 4), buy_self=P.buy_self(pantry, name))
        line['buy'] = None if name in unknown or unit is None else round(max(0, max(amount, minimums.get(key, 0)) - stock.get(key, 0) - pending.get(key, 0)), 4)
        if line['buy'] == 0: covered.append(line)
        else: (personal if line['buy_self'] else online).append(line)
    return dict(plan=p, online=online, personal=personal, covered=covered, blockers=blockers, ready=not blockers, ask_user=bool(blockers), state_version=version(docs))


def catalog(docs):
    names = {s['name'] for s in docs['pantry.json'].get('staples', [])}
    for r in docs['week.json']['recipes']:
        for i in recipe(docs, r['id'])['ingredients']:
            names.add(P.key_for(docs['pantry.json'], i['name']))
            names.update(i.get('choices', []))
    return names


def products(docs, raw, online=False):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 300: fail('invalid_items', 'Podaj od 1 do 300 produktów.')
    out = []
    for i in raw:
        if not isinstance(i, dict): fail('invalid_items', 'Nieprawidłowy produkt.')
        name = P.key_for(docs['pantry.json'], text(i.get('ingredient'), 'składnik'))
        if name not in catalog(docs): fail('unknown_ingredient', 'Nie rozpoznano powiązania produktu ze składnikiem.', details={'ingredient': name}, ask_user=True)
        unit = i.get('pack_unit')
        if unit not in UNITS: fail('unit_mismatch', 'Użyj g, ml lub szt. Nie przeliczaj jednostek bez danych.', ask_user=True)
        # Names encode preparation form; accept no fuzzy matching or inferred conversions.
        known_units = {x.get('unit') for r in docs['week.json']['recipes'] for x in recipe(docs, r['id'])['ingredients'] if (P.key_for(docs['pantry.json'], x['name']) == name or name in x.get('choices', [])) and x.get('amount') is not None}
        known_units.update(x['pack_unit'] for x in docs['pantry.json']['items'] if P.key_for(docs['pantry.json'], x.get('bought_against')) == name)
        if known_units and unit not in known_units: fail('unit_mismatch', 'Jednostka produktu nie pasuje do składnika. Potrzebne wyjaśnienie, bez automatycznej konwersji.', details={'ingredient': name, 'known_units': sorted(known_units)}, ask_user=True)
        if online and P.buy_self(docs['pantry.json'], name): fail('personal_item', 'Ten składnik ma odznaczone Kup.', details={'ingredient': name}, ask_user=True)
        out.append(dict(product=text(i.get('product'), 'produkt'), ingredient=name, pack_size=number(i.get('pack_size'), 'rozmiar opakowania', .001), pack_unit=unit, packs=number(i.get('packs'), 'opakowania', 1, True), shop=text(i.get('shop', 'frisco'), 'sklep', 100)))
    return out


def cooking_preview(docs, body):
    s = state(docs); pid = body.get('plan_id'); eid = body.get('entry_id')
    if pid or eid:
        p = s['plans'].get(pid)
        if not p: fail('not_found', 'Nie znaleziono planu.', 404)
        e = next((e for e in p['entries'] if e['id'] == eid), None)
        if not e: fail('not_found', 'Nie znaleziono posiłku w planie.', 404)
        if e.get('status') in ('cooked', 'eaten') or e.get('source_batch_id'): fail('already_prepared', 'Ten posiłek jest już przygotowany. Użyj gotowych porcji.', 409, ask_user=True)
        e = copy.deepcopy(e)
        if 'servings' in body and body['servings'] != e['servings']: fail('servings_conflict', 'Najpierw popraw liczbę porcji w planie.', 409, ask_user=True)
    else:
        e = entry(docs, dict(id='ad-hoc', date=body.get('date', today()), slot='meal', recipe_id=body.get('recipe_id'), servings=body.get('servings'), choices=body.get('choices', {}), ingredient_amounts=body.get('ingredient_amounts', {}), recipe_servings=body.get('recipe_servings'), quantities_confirmed_by_user=body.get('quantities_confirmed_by_user')))
    lines, blockers = requirements(docs, e); need = {}
    for i in lines:
        if i['amount'] is not None:
            key = (i['name'], i['unit']); need[key] = need.get(key, 0) + i['amount']
    stock = P.stock(docs['pantry.json'])
    for (name, unit), amount in need.items():
        if stock.get((name, unit), 0) + 1e-8 < amount:
            blockers.append(dict(code='stock_shortage', ingredient=name, unit=unit, required=amount, available=stock.get((name, unit), 0), question='Czy brakuje wpisu zakupu, użyto mniej lub innego produktu?'))
    return dict(entry=e, deductions=[dict(ingredient=k[0], unit=k[1], amount=round(v, 6)) for k, v in need.items()], blockers=blockers, ready=not blockers, ask_user=bool(blockers), state_version=version(docs))


def set_remaining(item, amount):
    item['remaining'] = round(amount, 6)
    item['qty'] = math.ceil(max(0, item['remaining']) / item['pack_size'])


def add_products(docs, items, event_id):
    pantry = docs['pantry.json']
    for index, i in enumerate(items):
        existing = next((x for x in pantry['items'] if x['name'] == i['product'] and P.key_for(pantry, x.get('bought_against')) == i['ingredient'] and x['pack_size'] == i['pack_size'] and x['pack_unit'] == i['pack_unit']), None)
        if existing:
            set_remaining(existing, P.remaining(existing) + i['packs'] * i['pack_size'])
        else:
            pantry['items'].append(dict(id=f'{event_id}-{index}', name=i['product'], bought_against=i['ingredient'], pack_size=i['pack_size'], pack_unit=i['pack_unit'], qty=i['packs'], remaining=i['packs'] * i['pack_size'], shop=i['shop'], cel=None, set=None, added_at=today()))
    pantry['updated_at'] = today()


def changes(before, after):
    out = []
    sections = [('pantry', {i['id']: i for i in before['pantry.json']['items']}, {i['id']: i for i in after['pantry.json']['items']})]
    for key in ('plans', 'orders', 'batches'): sections.append((key, state(before)[key], state(after)[key]))
    for kind, a, b in sections:
        for key in sorted(set(a) | set(b)):
            if a.get(key) != b.get(key): out.append(dict(kind=kind, id=key, before=a.get(key), after=b.get(key)))
    return copy.deepcopy(out)


def apply_action(docs, path, body, event_id):
    s = docs.setdefault(STATE, copy.deepcopy(state(docs)))
    if path == 'plans/save':
        p = plan(docs, body.get('plan')); previous = s['plans'].get(p['id'])
        if previous:
            for old in previous['entries']:
                if old.get('status') in ('cooked', 'eaten'):
                    new = next((e for e in p['entries'] if e['id'] == old['id']), None)
                    if not new or any(new.get(k) != old.get(k) for k in ('recipe_id', 'servings', 'date', 'choices', 'source_batch_id', 'ingredient_amounts', 'recipe_servings')):
                        fail('completed_entry_changed', 'Nie zmieniaj ugotowanego posiłku bez cofnięcia zdarzenia.', 409, ask_user=True)
                    new.update({k: old[k] for k in ('status', 'batch_id') if k in old})
        reserved = {}
        for candidate in [x for key,x in s['plans'].items() if key != p['id']] + [p]:
            for e in candidate['entries']:
                if e.get('status') == 'eaten': continue
                bid = e.get('source_batch_id') or e.get('batch_id')
                if bid: reserved[bid] = reserved.get(bid, 0) + e['servings']
        for bid, amount in reserved.items():
            if amount > s['batches'][bid]['remaining_servings'] + 1e-8:
                fail('batch_shortage', 'Te gotowe porcje są już przypisane do innych posiłków lub ich brakuje.', 409, {'batch_id': bid, 'requested': amount, 'available': s['batches'][bid]['remaining_servings']}, True)
        p['updated_at'] = timestamp(); s['plans'][p['id']] = p
        return {'plan': p}
    if path in ('orders/record', 'purchases/record'):
        if body.get('confirmed_by_user') is not True: fail('confirmation_required', 'Najpierw potwierdź z użytkownikiem zakup lub odbiór.', ask_user=True)
        items = products(docs, body.get('items'), online=path == 'orders/record')
        if path == 'orders/record':
            oid = text(body.get('order_id'), 'numer zamówienia', 100)
            if oid in s['orders']: fail('order_exists', 'To zamówienie już zapisano.', 409)
            s['orders'][oid] = dict(id=oid, items=items, status='pending', created_at=timestamp())
            return {'order': s['orders'][oid]}
        oid = body.get('order_id')
        if oid:
            order = s['orders'].get(oid)
            if not order or order['status'] != 'pending': fail('order_not_pending', 'To zamówienie nie oczekuje na odbiór.', 409, ask_user=True)
            # Explicit remainder is required; [] means all missing items cancelled/received.
            if not isinstance(body.get('remaining_order_items'), list): fail('delivery_resolution_required', 'Podaj pozostałe pozycje zamówienia lub [] po pełnym odbiorze.', ask_user=True)
            remainder = products(docs, body['remaining_order_items'], online=True) if body['remaining_order_items'] else []
            order.update(items=remainder, status='pending' if remainder else 'received')
        add_products(docs, items, event_id)
        return {'received': items, 'order_id': oid}
    if path == 'orders/cancel':
        if body.get('confirmed_by_user') is not True: fail('confirmation_required', 'Potwierdź faktyczne anulowanie zamówienia. Ta operacja zmienia tylko planer.', ask_user=True)
        order = s['orders'].get(body.get('order_id'))
        if not order or order['status'] != 'pending': fail('not_found', 'Brak oczekującego zamówienia.', 404)
        order['status'] = 'cancelled'
        return {'order': order}
    if path == 'cooking/record':
        preview = cooking_preview(docs, body)
        if not preview['ready']: fail('cooking_blocked', 'Nie odjęto zapasów. Wyjaśnij braki przed zapisem.', 409, preview, True)
        for line in preview['deductions']:
            left = line['amount']
            for item in docs['pantry.json']['items']:
                if P.key_for(docs['pantry.json'], item.get('bought_against')) != line['ingredient'] or item['pack_unit'] != line['unit']: continue
                take = min(left, P.remaining(item)); left -= take
                if take: set_remaining(item, P.remaining(item) - take)
                if left <= 1e-8: break
        e = preview['entry']; r = recipe(docs, e['recipe_id'])
        batch = dict(id=event_id, recipe_id=e['recipe_id'], name=r['name'], remaining_servings=e['servings'], prepared_servings=e['servings'], prepared_at=timestamp(), recipe_snapshot=r, choices=e['choices'], ingredient_amounts=e.get('ingredient_amounts', {}), recipe_servings=e.get('recipe_servings', r['servings_per_recipe']))
        s['batches'][event_id] = batch
        if body.get('plan_id'):
            saved = next(x for x in s['plans'][body['plan_id']]['entries'] if x['id'] == body['entry_id'])
            saved.update(status='cooked', batch_id=event_id)
        docs['pantry.json']['updated_at'] = today()
        return {'batch': batch, 'deductions': preview['deductions']}
    if path == 'meals/eat':
        e = None
        if body.get('plan_id'):
            p = s['plans'].get(body['plan_id'], {})
            e = next((x for x in p.get('entries', []) if x['id'] == body.get('entry_id')), None)
            if not e: fail('not_found', 'Brak posiłku w planie.', 404)
            if e.get('status') == 'eaten': fail('already_eaten', 'Ten posiłek już zapisano jako zjedzony.', 409)
        bid = (e.get('batch_id') or e.get('source_batch_id')) if e else body.get('batch_id')
        b = s['batches'].get(bid)
        amount = e['servings'] if e else number(body.get('servings'), 'porcje', .01)
        if not b or b['remaining_servings'] + 1e-8 < amount: fail('batch_shortage', 'Brakuje gotowych porcji.', 409, ask_user=True)
        b['remaining_servings'] = round(b['remaining_servings'] - amount, 6)
        if e: e['status'] = 'eaten'
        return {'batch_id': bid, 'remaining_servings': b['remaining_servings']}
    if path == 'pantry/adjust':
        item = next((x for x in docs['pantry.json']['items'] if x['id'] == body.get('item_id')), None)
        if not item: fail('not_found', 'Nie znaleziono produktu.', 404)
        if body.get('unit') != item['pack_unit']: fail('unit_mismatch', 'Jednostka korekty musi odpowiadać produktowi.', ask_user=True)
        reason = text(body.get('reason'), 'powód korekty', 500)
        amount = number(body.get('remaining'), 'pozostała ilość')
        set_remaining(item, amount); docs['pantry.json']['updated_at'] = today()
        return {'item': item, 'reason': reason}
    if path == 'events/undo':
        ev = next((x for x in s['events'] if x['id'] == body.get('event_id')), None)
        if not ev or ev.get('undone_by') or ev['operation'] == 'events/undo': fail('undo_unavailable', 'Nie można cofnąć tego zdarzenia.', 409, ask_user=True)
        for c in ev['changes']:
            current = next((x for x in docs['pantry.json']['items'] if x['id'] == c['id']), None) if c['kind'] == 'pantry' else s[c['kind']].get(c['id'])
            if current != c['after']: fail('undo_conflict', 'Późniejsza zmiana dotyczy tych samych danych. Cofnij ją najpierw lub skoryguj stan.', 409, ask_user=True)
        for c in ev['changes']:
            if c['kind'] == 'pantry':
                items = docs['pantry.json']['items']; items[:] = [x for x in items if x['id'] != c['id']]
                if c['before'] is not None: items.append(copy.deepcopy(c['before']))
            elif c['before'] is None: s[c['kind']].pop(c['id'], None)
            else: s[c['kind']][c['id']] = copy.deepcopy(c['before'])
        ev['undone_by'] = event_id
        return {'undone': ev['id']}
    fail('not_found', 'Nieznana operacja.', 404)


MUTATIONS = {'plans/save', 'orders/record', 'orders/cancel', 'purchases/record', 'cooking/record', 'meals/eat', 'pantry/adjust', 'events/undo'}


def mutate(docs, path, body, actor):
    if body.get('instruction_version') != instructions_version(): fail('instructions_outdated', 'Najpierw pobierz aktualne /api/agent/context.', 409)
    request_id = text(body.get('request_id'), 'request_id', 100)
    if not re.fullmatch(r'[A-Za-z0-9_-]{12,100}', request_id): fail('invalid_request_id', 'Użyj UUID lub unikalnego identyfikatora żądania (12–100 znaków).')
    try: fingerprint = digest({'path': path, 'body': body})
    except (ValueError, TypeError): fail('invalid_input', 'Żądanie musi zawierać poprawne dane JSON, bez NaN/Infinity.')
    previous = state(docs)['requests'].get(request_id)
    if previous:
        if previous['fingerprint'] != fingerprint: fail('request_id_conflict', 'Ten request_id był użyty z inną treścią.', 409)
        return {**copy.deepcopy(previous['response']), 'replayed': True}
    if body.get('state_version') != version(docs): fail('stale_state', 'Dane się zmieniły. Odczytaj aktualny stan i ponownie sprawdź zamiar użytkownika.', 409)
    working = copy.deepcopy(docs); eid = 'event-' + request_id
    result = apply_action(working, path, body, eid)
    s = working[STATE]
    s['events'].append(dict(id=eid, operation=path, actor=actor, at=timestamp(), changes=changes(docs, working)))
    response = dict(result=result, event_id=eid, request_id=request_id, replayed=False)
    # State version intentionally fetched on the next read, avoiding a self-referential hash.
    s['requests'][request_id] = dict(fingerprint=fingerprint, response=copy.deepcopy(response))
    docs.clear(); docs.update(working)
    return response


def envelope(docs, **payload):
    return {'instruction_version': instructions_version(), 'state_version': version(docs), **payload}


def read(docs, path, query):
    s = state(docs)
    if path == 'context':
        return envelope(docs, instructions=INSTRUCTIONS.read_text(), defaults={'days': 4, 'timezone': 'Europe/Warsaw'}, contract=contract(), incomplete_recipe_policy='Ask the user; unknown is never zero.')
    if path == 'meals': return envelope(docs, meals=meals(docs))
    if path.startswith('recipes/'): return envelope(docs, recipe=recipe(docs, path[len('recipes/'):]))
    if path == 'pantry': return envelope(docs, **P.view(docs['pantry.json']), items=[{**i, 'remaining': P.remaining(i)} for i in docs['pantry.json']['items']])
    if path == 'plans': return envelope(docs, plans=list(s['plans'].values()))
    if path.startswith('plans/'):
        p = s['plans'].get(path[len('plans/'):])
        if not p: fail('not_found', 'Brak planu.', 404)
        return envelope(docs, plan=p)
    if path == 'orders': return envelope(docs, orders=list(s['orders'].values()))
    if path == 'batches': return envelope(docs, batches=[{k: v for k, v in b.items() if k != 'recipe_snapshot'} for b in s['batches'].values()])
    if path == 'events': return envelope(docs, events=list(reversed(s['events'][-100:])))
    if path == 'template':
        start = date.fromisoformat(iso_day(query.get('start', [today()])[0]))
        try: days = int(query.get('days', ['4'])[0])
        except ValueError: fail('invalid_days', 'days musi być liczbą całkowitą.')
        number(days, 'dni', 1, True)
        if days > 366: fail('too_many_days', 'Jedna propozycja może obejmować maks. 366 dni. Własny plan może mieć do 1000 posiłków.')
        entries = []
        for offset in range(days):
            day = start + timedelta(days=offset)
            for index, e in enumerate(docs['week.json']['days'][day.weekday()]):
                entries.append(dict(id=f'{day.isoformat()}-{index}', date=day.isoformat(), slot=e['slot'], recipe_id=e['recipe_id'], servings=e['servings'], choices={}))
        return envelope(docs, plan=dict(id='plan-'+start.isoformat(), name='Plan od '+start.isoformat(), entries=entries), saved=False)
    fail('not_found', 'Nieznana operacja.', 404)


def contract():
    return {
        'base_url': '/api/agent',
        'authentication': 'Authorization: Bearer <secret>; owner browser cookie also accepted. Never send the secret in a URL.',
        'read': ['GET /context', 'GET /meals', 'GET /recipes/{recipe_id}', 'GET /pantry', 'GET /plans', 'GET /plans/{plan_id}', 'GET /template?start=YYYY-MM-DD&days=4', 'GET /batches', 'GET /orders', 'GET /events'],
        'common_write_fields': {'instruction_version': 'from context', 'state_version': 'from latest read/preview', 'request_id': 'UUID; reuse exact payload on retry'},
        'types': {
            'entry': {'id': 'unique within plan', 'date': 'YYYY-MM-DD', 'slot': 'breakfast/snack/lunch/dinner or other label', 'recipe_id': 'from meals', 'servings': 'positive number', 'choices': {'exact recipe ingredient name': 'one permitted alternative'}, 'source_batch_id': 'optional existing prepared batch', 'ingredient_amounts': 'optional {exact recipe ingredient name: {amount:number, unit:g/ml/szt}} for user-resolved missing amounts or actual quantities; amounts are for the whole recipe yield', 'recipe_servings': 'optional user-confirmed yield for those quantities', 'quantities_confirmed_by_user': 'must be true when supplying ingredient_amounts or recipe_servings; retain when reusing confirmed quantities'},
            'plan': {'id': 'stable plan ID', 'name': 'display name', 'entries': 'list of entry; any duration/subset, empty allowed'},
            'product': {'product': 'actual product name and form', 'ingredient': 'exact ingredient name or explicit pantry alias; no fuzzy substitutions', 'pack_size': 'positive number in pack_unit', 'pack_unit': 'g/ml/szt', 'packs': 'positive integer', 'shop': 'actual shop'},
        },
        'post': {
            '/shopping/preview': {'plan': 'proposed plan; no save, no mutation'},
            '/cooking/preview': {'plan_id': 'saved plan + entry_id, OR recipe_id + servings + choices for ad-hoc cooking'},
            '/plans/save': {'plan': 'plan; no changes to completed meals without undo'},
            '/orders/record': {'order_id': 'actual unique order reference', 'items': 'product[]', 'confirmed_by_user': True},
            '/orders/cancel': {'order_id': 'pending order reference; records cancellation, does not cancel at the store', 'confirmed_by_user': True},
            '/purchases/record': {'items': 'actual received product[]', 'confirmed_by_user': True, 'order_id': 'optional pending order reference', 'remaining_order_items': 'required with order_id: still pending product[], [] if none'},
            '/cooking/record': {'plan_id': 'saved plan ID', 'entry_id': 'saved entry ID; OR recipe_id + servings + choices for ad-hoc cooking', 'ad_hoc_amounts': 'ad-hoc cooking also accepts ingredient_amounts, recipe_servings, quantities_confirmed_by_user with the same meaning as entry'},
            '/meals/eat': {'plan_id': 'with entry_id; OR batch_id with servings'},
            '/pantry/adjust': {'item_id': 'pantry product ID', 'remaining': 'new absolute amount', 'unit': 'same unit as product', 'reason': 'user-provided correction/waste reason'},
            '/events/undo': {'event_id': 'event to reverse; rejects later conflicting changes'},
        },
        'errors': 'HTTP 409 means no change for stale state, duplicate ID conflict, stock shortage or outdated instructions. Examine code/details. ask_user=true means a user decision is required. Retry only the identical request after an uncertain network failure.',
    }


def post(docs, path, body, actor):
    if path == 'shopping/preview': return envelope(docs, **shopping(docs, body.get('plan')))
    if path == 'cooking/preview': return envelope(docs, **cooking_preview(docs, body))
    if path not in MUTATIONS: fail('not_found', 'Nieznana operacja.', 404)
    return mutate(docs, path, body, actor)
