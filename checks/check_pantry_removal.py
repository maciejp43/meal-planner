#!/usr/bin/env python3
"""Pantry removal acceptance: durable deletion without losing recipe or purchase links."""
import copy
import json
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import serve
import pantry_model
from check_week import fixture


def main():
    previous = serve.DATA
    with tempfile.TemporaryDirectory(prefix='pantry-removal-') as tmp:
        serve.DATA = Path(tmp)
        path = serve.DATA / 'pantry.json'
        def product(id, ingredient, qty):
            return {'id': id, 'name': id, 'bought_against': ingredient, 'qty': qty,
                    'pack_size': 100, 'pack_unit': 'g', 'shop': None, 'cel': None, 'set': None}
        milk = product('milk-pack', 'Mleko', 2)
        pantry = {'staples': [
            {'id': 'bread', 'name': 'Chleb pełnoziarnisty',
             'aliases': ['Chleb żytni', 'Pieczywo', 'Pieczywo pełnoziarniste', 'Pieczywo tostowe']},
            {'id': 'cinnamon', 'name': 'Cynamon', 'aliases': []}],
            'items': [product('bread-a', 'Chleb żytni', 1), product('bread-b', 'Pieczywo tostowe', 3), milk],
            'purchase_preferences': {'Chleb pełnoziarnisty': True, 'Mleko': False}}
        original_preferences = copy.deepcopy(pantry['purchase_preferences'])
        serve.write_json(path, pantry)
        doc, foods = fixture()
        doc['recipes'][0]['meal_type'] = 'breakfast'
        doc['recipes'][0]['ingredients'] = [
            {'name': name, 'food_id': 'fixture', 'grams': 200, 'shop': 'frisco'}
            for name in ('Chleb żytni', 'Pieczywo tostowe', 'Cynamon')]
        doc['days'] = [[{'recipe_id': 'test', 'slot': slot, 'servings': 1}
                        for slot in ('breakfast', 'lunch', 'dinner')] for _ in range(7)]
        serve.write_json(serve.DATA / 'week.json', doc)
        serve.write_json(serve.DATA / 'nutrition_foods.json', {'foods': foods})
        serve.write_json(serve.DATA / 'menu.json', {'dishes': []})
        server = serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def req(route, body=None):
            request = urllib.request.Request(f'http://127.0.0.1:{server.server_port}/api/{route}',
                data=json.dumps(body).encode() if body is not None else None,
                headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(request) as result:
                return json.load(result)
        try:
            assert pantry_model.stock(pantry)[('Chleb pełnoziarnisty', 'g')] == 400
            req('pantry/remove-ingredient', {'name': 'Cynamon'})
            assert all(g['name'] != 'Cynamon' for g in req('pantry')['staples'])
            req('pantry/remove-ingredient', {'name': 'Chleb żytni'})
            saved = json.loads(path.read_text())
            assert saved['items'] == [milk], 'Remove all and only linked stock'
            assert saved['purchase_preferences'] == original_preferences
            assert pantry_model.key_for(saved, 'Pieczywo tostowe') == 'Chleb pełnoziarnisty'
            assert not req('pantry')['staples'], 'Both removed rows stay absent after fresh read'
            shopping = req('week')['summary']['shopping']
            bread = next(line for line in shopping if line['name'] == 'Chleb pełnoziarnisty')
            assert bread['covered'] == 0 and bread['buy'] > 0 and bread['buy_self']
            assert len([line for line in shopping if line['name'] == 'Chleb pełnoziarnisty']) == 1
            current = req('week')['document']
            req('week/save', {'document': current})
            assert not req('pantry')['staples'], 'Saving recipes must not resurrect removed permanent rows'
            for invalid, status in [({}, 400), ({'name': None}, 400), ({'name': ''}, 400),
                                    ({'name': ['bread']}, 400), ({'name': 'Missing'}, 404)]:
                before = path.read_bytes()
                try:
                    req('pantry/remove-ingredient', invalid)
                except urllib.error.HTTPError as error:
                    assert error.code == status
                else:
                    raise AssertionError('Invalid removal accepted')
                assert path.read_bytes() == before
            req('pantry/add', {'name': 'New loaf', 'bought_against': 'Pieczywo',
                              'pack_size': 500, 'pack_unit': 'g', 'qty': 1})
            restored = req('pantry')
            row = next(g for g in restored['lunches'] if g['name'] == 'Chleb pełnoziarnisty')
            assert row['products'][0]['qty'] == 1 and row['buy_self']
            assert pantry_model.stock(restored['document'])[('Chleb pełnoziarnisty', 'g')] == 500
            req('pantry/remove-ingredient', {'name': 'Mleko'})
            assert not any(i['id'] == 'milk-pack' for i in req('pantry')['document']['items'])
            assert not list(serve.DATA.glob('*.tmp'))
        finally:
            server.shutdown(); server.server_close(); thread.join()
            serve.DATA = previous
    print('OK: ingredient removal/reload, alias stock, shopping ownership, re-add and invalid writes.')


if __name__ == '__main__':
    main()
