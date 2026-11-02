#!/usr/bin/env python3
"""Stock minimum acceptance: quantities, shopping routing and persisted settings."""
import copy
import json
from pathlib import Path
import sys
import tempfile
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'scripts'))
import pantry_model as P
import serve
import week
import plan
from check_week import fixture
from fixtures import dish, ingredient


def main():
    pantry={'staples':[{'id':'bread','name':'Chleb','aliases':['bread'],'category':'Pieczywo','minimum':{'amount':500,'unit':'g'}}],
            'purchase_preferences':{},'items':[{'id':'a','name':'Loaf','bought_against':'bread','pack_size':100,'pack_unit':'g','qty':2,'cel':None,'set':None}]}
    assert P.view(pantry)['staples'][0]['shortage']==300
    pantry['items'].append({'id':'b','name':'Other loaf','bought_against':'Chleb','pack_size':150,'pack_unit':'g','qty':2,'cel':None,'set':None})
    assert P.view(pantry)['staples'][0]['shortage']==0
    pantry['items'][1]['qty']=3
    assert P.view(pantry)['staples'][0]['shortage']==0
    pantry['items'][1]['pack_unit']='szt'
    assert P.view(pantry)['staples'][0]['shortage']==300, 'Never combine incompatible units'
    pantry['items']=pantry['items'][:1]
    doc,foods=fixture();doc['recipes'][0]['ingredients']=[{'name':'bread','grams':100,'food_id':'fixture','shop':'frisco'}]
    doc['recipes'][0]['yield']=1
    doc['days']=[[{'slot':'breakfast','recipe_id':'test','servings':1}]]+[[] for _ in range(6)]
    line=week.summarize(doc,foods,pantry)['shopping'][0]
    assert line['buy']==300 and line['minimum_shortage']==300, 'Top-up is not added twice to meal needs'
    doc['recipes'][0]['ingredients'][0]['grams']=800
    assert week.summarize(doc,foods,pantry)['shopping'][0]['buy']==600
    pantry['purchase_preferences']['Chleb']=True
    assert week.summarize(doc,foods,pantry)['shopping'][0]['buy_self']
    legacy=plan.shopping_list([dish('lunch',1,1000,ingredients=[ingredient('bread',100)])],pantry)
    assert not legacy['lunch'] and legacy['personal'][0]['amount']==300
    doc['recipes'][0].update(recipe_status='draft',yield_=None)
    doc['recipes'][0]['yield']=None
    doc['recipes'][0]['ingredients']=[{'name':'bread','grams':None,'food_id':None,'shop':None}]
    unknown=week.summarize(doc,foods,pantry)['shopping'][0]
    assert unknown['buy'] is None and unknown['minimum_shortage']==300
    original=serve.DATA
    with tempfile.TemporaryDirectory() as tmp:
        serve.DATA=Path(tmp);path=serve.DATA/'pantry.json';serve.write_json(path,pantry)
        try:
            serve.pantry_settings({'name':'bread','category':'Pieczywo','fixed':True,'minimum':{'amount':800,'unit':'g'}})
            saved=serve.pantry_read()
            assert saved['staples'][0]['minimum']['amount']==800 and saved['staples'][0]['shortage']==600
            assert saved['staples'][0]['buy_self']
            for invalid in [{'amount':-1,'unit':'g'},{'amount':True,'unit':'g'},{'amount':float('nan'),'unit':'g'},{'amount':1.5,'unit':'szt'},{'amount':10,'unit':'kg'}]:
                before=path.read_bytes()
                try:serve.pantry_settings({'name':'Chleb','category':'Pieczywo','fixed':True,'minimum':invalid})
                except serve.ApiError:pass
                else:raise AssertionError('Invalid minimum accepted')
                assert before==path.read_bytes()
            serve.pantry_settings({'name':'bread','category':'Produkty suche','fixed':False,'minimum':None})
            result=serve.pantry_read()
            assert not result['staples'] and result['lunches'][0]['category']=='Produkty suche'
            assert result['lunches'][0]['fixed'] is False and not P.minimums(result['document'])
        finally:serve.DATA=original
    print('OK: minimum shortages, compatible units, no duplicate top-ups, self-buy and persisted settings.')

if __name__=='__main__':main()
