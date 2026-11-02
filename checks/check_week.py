#!/usr/bin/env python3
"""R1–R3: fixed template arithmetic, missing data, validation and persisted HTTP flow.

Acceptance criteria are at the start of VERIFIER.md. All writes use a throwaway
copy, including HTTP approval. Source rows are tested independently of calculations.
"""
import copy
import json
import math
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import week as W


def fixture():
    foods = {'fixture': {'source_url': 'https://example.org/fixture',
                        'nutrients': {k: None for k, *_ in W.NUTRIENTS}}}
    foods['fixture']['nutrients'].update(kcal=100, protein_g=10, fat_g=0)
    recipe = {'id': 'test', 'name': 'Test', 'yield': 2, 'active_min': 1, 'total_min': 1,
              'steps': ['Prepare.'], 'prep_note': 'Fresh.',
              'ingredients': [{'food_id': 'fixture', 'name': 'Ingredient', 'grams': 200, 'shop': None}]}
    doc = {'schema_version': 1, 'revision': 0, 'status': 'draft', 'profile': {'weight_kg':80, 'goal_kg':85},
           'target_kcal':3000, 'recipes': [recipe], 'days': [[] for _ in range(7)]}
    doc['days'][0] = [{'recipe_id':'test', 'slot':'lunch', 'servings':2}]
    return doc, foods


def pure():
    doc, foods = fixture()
    result = W.summarize(doc, foods, {'items':[]})
    assert result['days'][0]['nutrition']['kcal']['value'] == 200, '2 portions = 200 kcal, not two batches'
    assert math.isclose(result['average']['kcal']['known'], 200 / 7), 'divide by all seven days'
    assert result['average']['kcal']['value'] is None, 'empty days must not be complete zeros'
    assert result['days'][0]['nutrition']['fat_g']['value'] == 0, 'sourced zero stays known'
    assert result['days'][0]['nutrition']['vitamin_d_ug']['value'] is None, 'missing is not zero'
    assert result['shopping'][0]['amount'] == 200
    doc['days'][1] = [{'recipe_id':'test', 'slot':'breakfast', 'servings':0.5}]
    pantry={'items':[{'name':'A real pack','bought_against':'Ingredient','pack_unit':'g','pack_size':100,'qty':1,'cel':2}]}
    result=W.summarize(doc,foods,pantry)
    assert result['shopping'][0]['amount']==250 and result['shopping'][0]['buy']==150
    assert len(result['shopping'])==1, 'repeated ingredient sums exactly once'
    assert len(result['days'])==7 and not result['complete_schedule']
    # An explicit stock link applies across the whole-food system, even an old reserved row.
    # The same pool must never be subtracted again for a second store.
    doc['recipes'][0]['ingredients'].append({'food_id':'fixture','name':'Ingredient','grams':200,'shop':'frisco'})
    result=W.summarize(doc,foods,pantry)
    assert sum(l['covered'] for l in result['shopping'])==100
    assert sum(l['buy'] for l in result['shopping'])==400
    assert pantry['items'][0]['qty']==1, 'planning never consumes pantry'
    for mutate in [lambda d:d.update(target_kcal=float('nan')),lambda d:d.update(target_kcal=float('inf')),
                   lambda d:d.update(revision=True),lambda d:d.update(days=d['days'][:6]),
                   lambda d:d['days'][0][0].update(servings=-1),lambda d:d['days'][0][0].update(servings=True),
                   lambda d:d['days'][0][0].update(recipe_id=[]),lambda d:d['days'][0][0].update(recipe_id='absent'),
                   lambda d:d['recipes'][0].update(**{'yield':0}),lambda d:d['recipes'][0]['ingredients'][0].update(food_id=[]),
                   lambda d:d['recipes'][0]['ingredients'][0].update(grams=float('inf'))]:
        bad=copy.deepcopy(doc);mutate(bad)
        try:W.validate(bad,foods)
        except W.WeekError:pass
        else:raise AssertionError('Invalid document accepted')
    badfoods=copy.deepcopy(foods);badfoods['fixture']['source_url']='javascript:alert(1)'
    try:W.validate(doc,badfoods)
    except W.WeekError:pass
    else:raise AssertionError('Unsafe source accepted')
    doc['status']='approved'
    edited=W.edited(doc,copy.deepcopy(doc),foods)
    assert edited['status']=='draft' and edited['revision']==1 and edited['approved_at'] is None
    assert doc['status']=='approved', 'edits must not mutate input'
    try:W.edited(edited,doc,foods)
    except W.WeekError:pass
    else:raise AssertionError('Stale write accepted')
    try:W.cart_list(edited,foods,pantry)
    except W.WeekError:pass
    else:raise AssertionError('Unapproved menu exported for cart')
    doc['days']=[[{'recipe_id':'test','slot':slot,'servings':1} for slot in ('breakfast','lunch','dinner')] for _ in range(7)]
    exported=W.cart_list(doc,foods,pantry)
    assert not exported['shopping_list']['pantry_topup'], 'no duplicate breakfast top-ups'
    assert exported['week_revision']==0


def sourced_seed():
    doc=json.loads((ROOT/'data/week.json').read_text())
    foods=json.loads((ROOT/'data/nutrition_foods.json').read_text())['foods']
    W.validate(doc,foods)
    for food in foods.values():
        assert food['nutrition_source']=='reference'
        for key,_,_,nid,_ in W.NUTRIENTS:
            val=food['nutrients'][key]
            row=food['source_rows'].get(key)
            if val is None:
                assert row is None
            else:
                assert row['fdc_id']==str(food['fdc_id'])
                assert int(row['nutrient_id'])==nid
                assert val==float(row['amount']), 'reference value changed from source'
    summary=W.summarize(doc,foods,{'items':[]},json.loads((ROOT/'data/menu.json').read_text()))
    assert not summary['complete_schedule'], 'two lunches are deliberately unfilled'
    assert all(d['nutrition']['kcal']['value'] is None for d in summary['days']), 'draft quantities are unknown'
    assert summary['average']['iodine_ug']['value'] is None
    old={d['id'] for d in json.loads((ROOT/'data/menu.json').read_text())['dishes']}
    assert old == {r['legacy_dish_id'] for r in doc['recipes'] if r.get('legacy_dish_id')}
    assert sum(r.get('recipe_status') == 'draft' for r in doc['recipes']) == 8
    from collections import Counter
    counts = {slot: Counter(e['recipe_id'] for day in doc['days'] for e in day if e['slot']==slot)
              for slot in ('breakfast','snack','dinner')}
    assert sorted(counts['breakfast'].values()) == [1,2,2,2]
    assert sorted(counts['dinner'].values()) == [2,2,3]
    assert list(counts['snack'].values()) == [7]
    eggs = next(r for r in doc['recipes'] if r['name'].startswith('Jajecznica'))
    assert counts['breakfast'][eggs['id']] == 1
    assert next(i for i in eggs['ingredients'] if i['name']=='Jaja')['amount'] == 5
    skyr = next(r for r in doc['recipes'] if r['id']=='dinner-skyr-z-orzechami-i-mrozonymi-owocami')
    assert counts['dinner'][skyr['id']] == 3


def http_flow():
    # Spawn a real HTTP server with isolated data; it publishes its chosen port once ready.
    with tempfile.TemporaryDirectory(prefix='week-check-') as tmp:
        path=Path(tmp)
        for name in ('week.json','nutrition_foods.json','pantry.json','menu.json'):
            (path/name).write_bytes((ROOT/'data'/name).read_bytes())
        doc, foods = fixture()
        doc['days'] = [[{'recipe_id':'test','slot':slot,'servings':1} for slot in ('breakfast','lunch','dinner')] for _ in range(7)]
        (path/'week.json').write_text(json.dumps(doc))
        (path/'nutrition_foods.json').write_text(json.dumps({'foods':foods}))
        script="""import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import serve
serve.DATA=Path(sys.argv[2])
server=serve.ThreadingHTTPServer(('127.0.0.1',0),serve.Handler)
print(server.server_port,flush=True)
server.serve_forever()
"""
        p=subprocess.Popen([sys.executable,'-c',script,str(ROOT/'scripts'),tmp],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            port=p.stdout.readline().strip()
            assert port, p.stderr.read()
            def request(route,body=None):
                req=urllib.request.Request(f'http://127.0.0.1:{port}'+route,
                    data=None if body is None else json.dumps(body).encode(),
                    headers={'Content-Type':'application/json'})
                try:
                    with urllib.request.urlopen(req,timeout=10) as res:return res.status,json.load(res)
                except urllib.error.HTTPError as e:return e.code,json.load(e)
            code,initial=request('/api/week');assert code==200
            original=copy.deepcopy(initial['document']);doc=copy.deepcopy(original)
            doc['days'][0][0]['servings']=2
            doc['target_kcal']=3100
            code,saved=request('/api/week/save',{'document':doc});assert code==200,saved
            ondisk=json.loads((path/'week.json').read_text())
            assert ondisk['target_kcal']==3100 and ondisk['days'][0][0]['servings']==2
            code,reloaded=request('/api/week');assert reloaded==saved
            expected=initial['summary']['days'][0]['nutrition']['kcal']['value']+initial['summary']['days'][0]['meals'][0]['nutrition']['kcal']['value']
            assert math.isclose(saved['summary']['days'][0]['nutrition']['kcal']['value'],expected)
            assert saved['summary']['shopping']!=initial['summary']['shopping']
            before=(path/'week.json').read_bytes()
            assert request('/api/week/save',{'document':original})[0]==409
            bad=copy.deepcopy(saved['document']);bad['days'][0][0]['servings']=float('nan')
            assert request('/api/week/save',{'document':bad})[0]==400
            assert (path/'week.json').read_bytes()==before
            code,approved=request('/api/week/approve',{'revision':saved['document']['revision']});assert code==200
            assert approved['document']['status']=='approved'
            assert json.loads((path/'week.json').read_text())['status']=='approved'
            assert request('/api/week/approve',{'revision':0})[0]==409
            code,changed=request('/api/week/save',{'document':approved['document']});assert code==200
            assert changed['document']['status']=='draft'
            incomplete=copy.deepcopy(changed['document']);incomplete['days'][0]=[]
            code,empty=request('/api/week/save',{'document':incomplete});assert code==200
            assert request('/api/week/approve',{'revision':empty['document']['revision']})[0]==400
            assert not list(path.glob('*.tmp'))
            assert (path/'pantry.json').read_bytes()==(ROOT/'data/pantry.json').read_bytes()
        finally:
            p.terminate();p.wait(timeout=5)



def cart_handoff_check():
    import contextlib
    import hashlib
    import io
    import check_cart_pending as C
    with tempfile.TemporaryDirectory(prefix='week-cart-check-') as tmp:
        root=Path(tmp);data=root/'data';data.mkdir()
        for name in ('week.json','nutrition_foods.json','pantry.json','plan.json','menu.json'):
            (data/name).write_bytes((ROOT/'data'/name).read_bytes())
        doc, foods = fixture();doc['status']='approved'
        doc['days'] = [[{'recipe_id':'test','slot':slot,'servings':1} for slot in ('breakfast','lunch','dinner')] for _ in range(7)]
        (data/'nutrition_foods.json').write_text(json.dumps({'foods':foods}))
        (data/'week.json').write_text(json.dumps(doc))
        foods=json.loads((data/'nutrition_foods.json').read_text())['foods']
        pantry=json.loads((data/'pantry.json').read_text())
        handoff=W.cart_list(doc,foods,pantry)
        pending={'week_revision':doc['revision'],'plan_date':handoff['date'],
                 'shopping_snapshot':handoff,'pantry_before_sha256':hashlib.sha256((data/'pantry.json').read_bytes()).hexdigest(),
                 'items':[],'unfilled':[{**l,'reason':'Test: intentionally not bought'} for l in handoff['shopping_list']['lunch']]}
        (data/'cart_pending.json').write_text(json.dumps(pending))
        previous=(C.REPO,C.PENDING,C.PLAN,C.PANTRY)
        C.REPO,C.PENDING,C.PLAN,C.PANTRY=root,data/'cart_pending.json',data/'plan.json',data/'pantry.json'
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                assert C.main()==0, 'a fully accounted full-week cart must validate'
                doc['revision']+=1;(data/'week.json').write_text(json.dumps(doc))
                assert C.main()==1, 'a cart for an older menu must fail'
        finally:
            C.REPO,C.PENDING,C.PLAN,C.PANTRY=previous

if __name__=='__main__':
    pure();sourced_seed();http_flow();cart_handoff_check()
    print('OK: fixed-week arithmetic, source provenance, missing data, validation, shopping and persisted HTTP edit/approve flow.')
