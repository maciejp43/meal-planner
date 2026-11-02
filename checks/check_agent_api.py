#!/usr/bin/env python3
"""Accepted agent rules: flexible plans, exact stock, retries, choices, receipts and undo."""
import copy
import json
import sys
from pathlib import Path
from uuid import uuid4
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'scripts'))
import agent_api as A
import agent_access as K
import pantry_model as P


def fixture():
    def ingredient(name,amount=None,unit='g',**extra):return dict(name=name,amount=amount,unit=unit,**extra)
    recipe=dict(id='shake',name='Shake',meal_type='snack',recipe_status='draft',**{'yield':1},ingredients=[ingredient('Masło orzechowe',30),ingredient('Kefir',100,'ml'),ingredient('Owoce',100,choices=['Maliny','Truskawki'])])
    incomplete=dict(id='oats',name='Owsianka',meal_type='breakfast',recipe_status='draft',**{'yield':1},ingredients=[ingredient('Płatki'),ingredient('Kefir',50,'ml')])
    pantry=dict(items=[],staples=[dict(id='pb',name='Masło orzechowe',aliases=[],minimum={'amount':500,'unit':'g'}),dict(id='kefir',name='Kefir',aliases=[])],purchase_preferences={'Maliny':True})
    return {'week.json':{'recipes':[recipe,incomplete],'days':[[{'recipe_id':'shake','slot':'snack','servings':1}] for _ in range(7)]},'menu.json':{'dishes':[]},'pantry.json':pantry}


def plan(entries=1):
    return dict(id='four-days',name='Wybrane posiłki',entries=[dict(id='meal-'+str(i),date='2026-11-'+str(2+i).zfill(2),slot='snack',recipe_id='shake',servings=1,choices={'Owoce':'Truskawki'}) for i in range(entries)])


def product(name,unit,amount,packs=1):return dict(product=name+' produkt',ingredient=name,pack_size=amount,pack_unit=unit,packs=packs,shop='frisco')


def write(d,path,**body):
    body.update(instruction_version=A.instructions_version(),state_version=A.version(d),request_id=str(uuid4()))
    return A.mutate(d,path,body,'test'),body


def rejected(d,code,fn):
    before=copy.deepcopy(d)
    try:fn()
    except A.Error as e:assert e.payload['code']==code,(e.payload,code)
    else:raise AssertionError('Expected '+code)
    assert d==before,'Rejected request changed state'


def main():
    d=fixture();p=plan(6)
    # Arbitrary duration and subsets, no lunch/nutrition requirements; preview never saves.
    before=copy.deepcopy(d);preview=A.post(d,'shopping/preview',{'plan':p},'test')
    assert d==before and preview['ready']
    assert next(i for i in preview['online'] if i['ingredient']=='Masło orzechowe')['buy']==500
    write(d,'plans/save',plan=p)
    body={'plan':plan(1),'request_id':str(uuid4()),'state_version':A.version(d),'instruction_version':A.instructions_version()}
    first=A.mutate(d,'plans/save',body,'test');saved=copy.deepcopy(d)
    again=A.mutate(d,'plans/save',body,'test');assert again['replayed'] and d==saved and first['event_id']==again['event_id']
    rejected(d,'request_id_conflict',lambda:A.mutate(d,'plans/save',{**body,'plan':plan(2)},'test'))
    rejected(d,'stale_state',lambda:A.mutate(d,'plans/save',{**body,'request_id':str(uuid4())},'test'))
    rejected(d,'instructions_outdated',lambda:A.mutate(d,'plans/save',{**body,'instruction_version':'old'},'test'))
    # Alternative choice respects its own purchasing preference.
    alternative=plan();alternative['entries'][0]['choices']={'Owoce':'Maliny'}
    assert any(i['ingredient']=='Maliny' for i in A.shopping(d,alternative)['personal'])
    alternative['entries'][0]['choices']={}
    assert A.shopping(d,alternative)['blockers'][0]['code']=='choose_ingredient'
    bad=plan();bad['entries'][0]['choices']={'Owoce':'Cukier'}
    rejected(d,'invalid_choice',lambda:A.shopping(d,bad))
    unknown=plan();unknown['entries'][0]['recipe_id']='oats';unknown['entries'][0]['choices']={}
    result=A.shopping(d,unknown)
    assert any(i['ingredient']=='Płatki' and i['buy'] is None for i in result['online'])
    assert any(i['ingredient']=='Kefir' and i['buy']==50 for i in result['online'])
    # A user's answer can resolve missing quantities in a saved plan without editing the base recipe.
    unknown['entries'][0].update(ingredient_amounts={'Płatki':{'amount':80,'unit':'g'}},quantities_confirmed_by_user=True)
    assert A.shopping(d,unknown)['ready']
    assert next(i for i in A.shopping(d,unknown)['online'] if i['ingredient']=='Płatki')['buy']==80
    assert d['week.json']['recipes'][1]['ingredients'][0]['amount'] is None
    unconfirmed=copy.deepcopy(unknown);unconfirmed['entries'][0]['quantities_confirmed_by_user']=False
    rejected(d,'confirmation_required',lambda:A.shopping(d,unconfirmed))
    resolved=fixture();resolved['week.json']['recipes'][1]['yield']=None
    resolved_plan=copy.deepcopy(unknown);resolved_plan['entries'][0]['recipe_servings']=2
    write(resolved,'plans/save',plan=resolved_plan)
    write(resolved,'purchases/record',items=[product('Płatki','g',500),product('Kefir','ml',1000)],confirmed_by_user=True)
    write(resolved,'cooking/record',plan_id='four-days',entry_id='meal-0')
    assert P.stock(resolved['pantry.json'])[('Płatki','g')]==460
    assert P.stock(resolved['pantry.json'])[('Kefir','ml')]==975
    assert resolved[A.STATE]['plans']['four-days']['entries'][0]['ingredient_amounts']['Płatki']['amount']==80
    # Orders offset shopping but cannot be cooked until received.
    items=[product('Masło orzechowe','g',500),product('Kefir','ml',1000),product('Truskawki','g',500)]
    rejected(d,'personal_item',lambda:write(d,'orders/record',order_id='bad',items=[product('Maliny','g',500)],confirmed_by_user=True))
    write(d,'orders/record',order_id='frisco-1',items=items,confirmed_by_user=True)
    assert not d['pantry.json']['items']
    assert not A.shopping(d,plan())['online']
    rejected(d,'cooking_blocked',lambda:write(d,'cooking/record',plan_id='four-days',entry_id='meal-0'))
    rejected(d,'unit_mismatch',lambda:write(d,'purchases/record',items=[product('Kefir','g',1000)],confirmed_by_user=True))
    rejected(d,'delivery_resolution_required',lambda:write(d,'purchases/record',order_id='frisco-1',items=items,confirmed_by_user=True))
    received,request=write(d,'purchases/record',order_id='frisco-1',items=items,remaining_order_items=[],confirmed_by_user=True)
    snapshot=copy.deepcopy(d);assert A.mutate(d,'purchases/record',request,'test')['replayed'] and d==snapshot
    rejected(d,'order_not_pending',lambda:write(d,'purchases/record',order_id='frisco-1',items=items,remaining_order_items=[],confirmed_by_user=True))
    # An extra pack of a different size contributes actual amount, never pack-count equivalence.
    write(d,'purchases/record',items=[product('Masło orzechowe','g',200)],confirmed_by_user=True)
    cooked,request=write(d,'cooking/record',plan_id='four-days',entry_id='meal-0')
    stock=P.stock(d['pantry.json']);assert stock[('Masło orzechowe','g')]==670 and stock[('Kefir','ml')]==900
    assert not A.shopping(d,plan())['online'], 'Already cooked occurrence should not be bought again; stock covers minimum'
    snapshot=copy.deepcopy(d);A.mutate(d,'cooking/record',request,'test');assert d==snapshot
    rejected(d,'already_prepared',lambda:write(d,'cooking/record',plan_id='four-days',entry_id='meal-0'))
    eaten,_=write(d,'meals/eat',plan_id='four-days',entry_id='meal-0')
    assert P.stock(d['pantry.json'])==stock
    write(d,'events/undo',event_id=eaten['event_id'])
    assert d[A.STATE]['batches'][cooked['event_id']]['remaining_servings']==1
    write(d,'events/undo',event_id=cooked['event_id'])
    assert P.stock(d['pantry.json'])[('Masło orzechowe','g')]==700
    # Ad-hoc cooking scales yield; leftovers cover future entries and cannot be reused twice.
    d['week.json']['recipes'][0]['yield']=2
    batch,_=write(d,'cooking/record',recipe_id='shake',servings=2,choices={'Owoce':'Truskawki'})
    assert P.stock(d['pantry.json'])[('Masło orzechowe','g')]==670
    leftover=plan(2)
    for e in leftover['entries']:e['source_batch_id']=batch['event_id']
    write(d,'plans/save',plan=leftover)
    assert not A.shopping(d,leftover)['blockers']
    excess=copy.deepcopy(leftover);excess['entries'][0]['servings']=3
    assert A.shopping(d,excess)['blockers'][0]['code']=='batch_shortage'
    write(d,'meals/eat',plan_id='four-days',entry_id='meal-0')
    assert A.shopping(d,leftover)['ready']
    # Correction has a reason; undo cannot overwrite a later edit to the same item.
    item=d['pantry.json']['items'][0]
    corrected,_=write(d,'pantry/adjust',item_id=item['id'],remaining=300,unit='g',reason='Zważono')
    write(d,'pantry/adjust',item_id=item['id'],remaining=250,unit='g',reason='Zważono ponownie')
    rejected(d,'undo_conflict',lambda:write(d,'events/undo',event_id=corrected['event_id']))
    # Hash-only credentials and revocation.
    key=K.create(d,'Instinct');assert key['token'] not in json.dumps(d)
    assert K.authenticate(d,'Bearer '+key['token'])
    assert 'hash' not in json.dumps(K.listing(d))
    K.revoke(d,key['id']);assert K.authenticate(d,'Bearer '+key['token']) is None
    from pantry_ops import cook_dish, undo_cook, record_cart, CookError
    exact={'items':[{'id':'jar','name':'Jar','bought_against':'Masło orzechowe','pack_size':500,'pack_unit':'g','qty':1,'remaining':470,'cel':None,'set':None,'shop':'frisco'}], 'staples':[], 'updated_at':'2026-11-01'}
    dish={'id':'legacy','name':'Test','portions':1,'components':[{'ingredients':[{'name':'Masło orzechowe','buy':{'amount':30,'unit':'g'}}]}]}
    after,event=cook_dish(exact,dish,'2026-11-02')
    assert after['items'][0]['remaining']==440
    assert undo_cook(after,event)==exact
    staged={'items':[{'product':'Jar','bought_against':'Masło orzechowe','pack_size':500,'pack_unit':'g','qty':1,'shop':'frisco','for':'lunch'}]}
    restocked,_=record_cart(after,staged,'2026-11-02')
    assert P.stock(restocked)[('Masło orzechowe','g')]==940
    print('OK: agent flexibility, shopping, units, alternatives, pending/received, exact cooking, leftovers, replay, undo and credentials')

if __name__=='__main__':main()
