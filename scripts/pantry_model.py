"""Explicit ingredient grouping and purchasing preferences; no guessed product matches."""

def key_for(pantry, name):
    for row in pantry.get('staples', []):
        if name == row['name'] or name in row.get('aliases', []):
            return row['name']
    return name


def buy_self(pantry, name):
    return pantry.get('purchase_preferences', {}).get(key_for(pantry, name), False)


def stock(pantry):
    result = {}
    for item in pantry.get('items', []):
        if not item.get('bought_against'):
            continue
        key = (key_for(pantry, item['bought_against']), item['pack_unit'])
        result[key] = result.get(key, 0) + item['qty'] * item['pack_size']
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
    return {'staples': staples, 'lunches': list(lunches.values())}
