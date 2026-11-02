#!/usr/bin/env python3
"""November acceptance: drafts, durable purchasing preference and shared pantry stock."""
import copy
import json
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'scripts'))
import week
import pantry_model as P
import pantry_ops
import plan
import serve
from check_week import fixture


def pantry_fixture():
    return {'updated_at':None,'staples':[{'id':'tomato','name':'Pomidor','aliases':['tomato']}],
            'purchase_preferences':{},'items':[]}


def product(name='Pack', ingredient='tomato', qty=1):
    return {'id':'pack','name':name,'bought_against':ingredient,'pack_size':100,'pack_unit':'g',
            'qty':qty,'cel':None,'set':None,'shop':'frisco','added_at':'2026-11-01'}


def pure():
    pantry=pantry_fixture();pantry['items']=[product()]
    assert len(P.view(pantry)['staples'])==1 and not P.view(pantry)['lunches']
    pantry['items'][0]['qty']=0
    assert P.view(pantry)['staples'][0]['products'][0]['qty']==0
    pantry['items'].append({**product(ingredient='rice',qty=0),'id':'rice'})
    assert not P.view(pantry)['lunches']
    pantry['items'][1]['qty']=1
    assert len(P.view(pantry)['lunches'])==1
    pantry['purchase_preferences']['Pomidor']=True
    assert P.buy_self(pantry,'tomato')
    pantry['items'][0]['qty']=1
    doc,foods=fixture()
    doc['recipes'][0]['ingredients']=[{'name':'tomato','food_id':'fixture','grams':200,'shop':'frisco'},
                                    {'name':'Pomidor','food_id':'fixture','grams':200,'shop':'frisco'}]
    doc['days']=[[{'recipe_id':'test','slot':s,'servings':1} for s in ('breakfast','lunch','dinner')] for _ in range(7)]
    doc['status']='approved'
    summary=week.summarize(doc,foods,pantry)
    assert len(summary['shopping'])==1
    assert summary['shopping'][0]['amount']==4200 and summary['shopping'][0]['covered']==100
    handoff=week.cart_list(doc,foods,pantry)
    assert not handoff['shopping_list']['lunch'] and handoff['shopping_list']['personal'][0]['buy']==4100
    pantry['purchase_preferences']['Pomidor']=False
    changed=week.cart_list(doc,foods,pantry)
    assert changed['shopping_list']!=handoff['shopping_list']
    assert changed['shopping_list']['lunch'][0]['amount']==4100
    # An unknown requirement contaminates the whole ingredient, never a partial total.
    draft={'id':'draft','name':'Draft','recipe_status':'draft','meal_type':'breakfast',
           'ingredients':[{'name':'Pomidor','grams':None,'food_id':None}]}
    doc['recipes'].append(draft);doc['days'][0].append({'recipe_id':'draft','slot':'snack','servings':1})
    result=week.summarize(doc,foods,pantry)
    assert result['shopping'][0]['amount'] is None and result['shopping'][0]['buy'] is None
    assert result['days'][0]['nutrition']['kcal']['value'] is None
    try:week.cart_list(doc,foods,pantry)
    except week.WeekError:pass
    else:raise AssertionError('Unknown quantities exported')
    # Modern lunch cooking can draw on shared staples, and undo restores them.
    dish={'id':'lunch','name':'Lunch','portions':1,'components':[{'ingredients':[
        {'name':'tomato','buy':{'amount':100,'unit':'g'},'shop':'frisco'}]}]}
    pantry['items'][0]['cel']=2
    cooked,event=pantry_ops.cook_dish(pantry,dish,'2026-11-01')
    assert cooked['items'][0]['qty']==0
    assert pantry_ops.undo_cook(cooked,event)==pantry
    pantry['purchase_preferences']['Pomidor']=True
    lunchlist=plan.shopping_list([dish],{**pantry,'items':[]})
    assert not lunchlist['lunch'] and lunchlist['personal'][0]['name']=='Pomidor'
    staged={'items':[{'product':'Pack','bought_against':'tomato','pack_size':100,'pack_unit':'g','qty':1,'shop':'frisco','for':'lunch'}]}
    replenished,_=pantry_ops.record_cart(cooked,staged,'2026-11-01')
    assert len(replenished['items'])==2 and replenished['items'][0]['qty']==1
    assert P.buy_self(replenished,'tomato')==P.buy_self(cooked,'tomato')
    scheduled = {'revision':1,'recipes':[{'id':'a','legacy_dish_id':'a'}],
                 'days':[[{'slot':'breakfast','recipe_id':'draft','servings':1}] for _ in range(7)]}
    replaced = week.with_lunch_plan(scheduled, {'dishes':[{'id':'a','portions':2},{'id':'b','name':'B','portions':3}]})
    assert sum(e['slot']=='lunch' for day in replaced['days'] for e in day)==5
    assert sum(e['slot']=='breakfast' for day in replaced['days'] for e in day)==7
    assert replaced['revision']==2 and replaced['status']=='draft'
    assert not any(e['slot']=='lunch' for day in scheduled['days'] for e in day)
    print('OK: draft completeness, shared stock, self-buy export, depletion and replenishment')


def http():
    original=(serve.DATA, plan.DATA, plan.PLANS)
    with tempfile.TemporaryDirectory(prefix='meal-library-check-') as tmp:
        data=Path(tmp);serve.DATA=data;plan.DATA=data;plan.PLANS=data/'plans';plan.PLANS.mkdir()
        for name in ['week.json','menu.json','nutrition_foods.json','plan.json']:
            (data/name).write_bytes((ROOT/'data'/name).read_bytes())
        (data/'pantry.json').write_text(json.dumps(pantry_fixture()))
        server=serve.ThreadingHTTPServer(('127.0.0.1',0),serve.Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        def req(route,body=None):
            request=urllib.request.Request(f'http://127.0.0.1:{server.server_port}/api/'+route,
                    data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(request) as response:return json.load(response)
        try:
            initial=req('week');doc=initial['document'];doc['recipes'][0]['name']='Owsianka — mój szkic'
            doc['recipes'][0]['ingredients'][0].update(amount=50,unit='g',quantity_note='2 łyżki ≈ 50 g')
            req('week/save',{'document':doc})
            saved=req('week')['document']['recipes'][0]
            assert saved['name']=='Owsianka — mój szkic'
            assert saved['ingredients'][0]['amount']==50 and saved['ingredients'][0]['quantity_note']=='2 łyżki ≈ 50 g'
            p=req('pantry/add',{'name':'Real tomatoes','bought_against':'tomato','pack_size':250,'pack_unit':'g','qty':1})['item']
            req('pantry/preference',{'name':'tomato','buy_self':True})
            assert req('pantry')['staples'][0]['buy_self']
            assert json.loads((data/'pantry.json').read_text())['purchase_preferences']['Pomidor']
            shopping=req('week')['summary']['shopping']
            assert next(l for l in shopping if l['name']=='Pomidor')['buy_self']
            req('pantry/qty',{'id':p['id'],'qty':0})
            assert req('pantry')['staples'][0]['products'][0]['qty']==0
            req('pantry/qty',{'id':p['id'],'qty':1})
            assert req('pantry')['staples'][0]['buy_self']
            before=(data/'pantry.json').read_bytes()
            try:req('pantry/preference',{'name':'tomato','buy_self':'false'})
            except urllib.error.HTTPError as e:assert e.code==400
            else:raise AssertionError('Invalid preference accepted')
            assert before==(data/'pantry.json').read_bytes()
            lunch=req('pantry/add',{'name':'Rice pack','bought_against':'rice','pack_size':500,'pack_unit':'g','qty':1})['item']
            assert len(req('pantry')['lunches'])==1
            req('pantry/qty',{'id':lunch['id'],'qty':0})
            assert not req('pantry')['lunches']
            original_nonlunch = [[e for e in day if e['slot'] != 'lunch'] for day in req('week')['document']['days']]
            selected=req('plan/dishes',{'dishes':['gochujang-chicken','mapo-tofu','kung-pao-chicken']})['plan']
            updated=req('week')['document']
            assert sum(e['slot']=='lunch' for day in updated['days'] for e in day)==6
            assert [[e for e in day if e['slot'] != 'lunch'] for day in updated['days']]==original_nonlunch
            assert updated['status']=='draft'
            with urllib.request.urlopen(f'http://127.0.0.1:{server.server_port}/data/pantry.json') as response:
                assert json.load(response)==json.loads((data/'pantry.json').read_text())
            assert not list(data.glob('*.tmp'))
        finally:
            server.shutdown();server.server_close();thread.join();serve.DATA,plan.DATA,plan.PLANS=original
    print('OK: HTTP draft edits, pantry ownership and quantity persist on isolated disk')


if __name__=='__main__':
    pure();http()
