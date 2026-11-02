"""Explicit ingredient grouping and purchasing preferences; no guessed product matches."""

def key_for(pantry, name):
    for row in pantry.get('staples', []):
        if name == row['name'] or name in row.get('aliases', []):
            return row['name']
    return name


def buy_self(pantry, name):
    return pantry.get('purchase_preferences', {}).get(key_for(pantry, name), False)


def remaining(item):
    return item.get('remaining', item['qty'] * item['pack_size'])


def stock(pantry):
    result = {}
    for item in pantry.get('items', []):
        if not item.get('bought_against'):
            continue
        key = (key_for(pantry, item['bought_against']), item['pack_unit'])
        result[key] = result.get(key, 0) + remaining(item)
    return result


def view(pantry):
    staples = [{**s, 'products': [], 'buy_self': buy_self(pantry, s['name'])}
               for s in pantry.get('staples', []) if s.get('listed', True)]
    by_name = {s['name']: s for s in staples}
    lunches = {}
    for item in pantry['items']:
        key = key_for(pantry, item.get('bought_against') or item['name'])
        if key in by_name:
            by_name[key]['products'].append(item)
        elif item['qty'] > 0:
            row = lunches.setdefault(key, {'name': key, 'products': [], 'buy_self': buy_self(pantry, key)})
            row['products'].append(item)
    definitions = {s['name']: s for s in pantry.get('staples', [])}
    amounts = stock(pantry)
    for row in staples + list(lunches.values()):
        definition = definitions.get(row['name'], {})
        row['fixed'] = row['name'] in by_name
        row['category'] = definition.get('category', 'Pozostałe')
        row['minimum'] = definition.get('minimum') if row['fixed'] else None
        row['on_hand'] = amounts.get((row['name'], row['minimum']['unit']), 0) if row['minimum'] else None
        row['shortage'] = round(max(0, row['minimum']['amount'] - row['on_hand']), 2) if row['minimum'] else 0
    return {'staples': staples, 'lunches': list(lunches.values()), 'categories': CATEGORIES,
            'replenishment': replenishment(pantry)}


CATEGORIES = ['Pieczywo', 'Nabiał i jaja', 'Mięso i ryby', 'Warzywa i owoce',
              'Mrożonki', 'Produkty suche', 'Puszki i słoiki', 'Dodatki i przyprawy', 'Pozostałe']


def minimums(pantry):
    return {(s['name'], s['minimum']['unit']): s['minimum']['amount']
            for s in pantry.get('staples', []) if s.get('listed', True) and s.get('minimum')}


def replenishment(pantry):
    available = stock(pantry)
    return [{'name': name, 'unit': unit, 'minimum': amount,
             'on_hand': available.get((name, unit), 0),
             'buy': round(max(0, amount - available.get((name, unit), 0)), 2),
             'buy_self': buy_self(pantry, name)}
            for (name, unit), amount in minimums(pantry).items()]
