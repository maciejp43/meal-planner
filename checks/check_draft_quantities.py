#!/usr/bin/env python3
"""Supplied draft portions survive saves; shopping units and alternatives stay honest."""
import copy
from check_week import fixture
import week


def main():
    doc,foods=fixture()
    r=doc['recipes'][0]
    r.update(recipe_status='draft', **{'yield':1})
    r['ingredients']=[
        {'name':'Kefir','grams':None,'amount':1000/3,'unit':'ml','quantity_note':'1/3 l'},
        {'name':'Masło orzechowe','grams':50,'amount':50,'unit':'g','quantity_note':'2 łyżki ≈ 50 g'},
        {'name':'Owoce do wyboru','grams':100,'choices':['Truskawki','Maliny']},
        {'name':'Jaja','grams':None,'amount':5,'unit':'szt'},
        {'name':'Orzechy','grams':None},
    ]
    doc['days']=[[{'recipe_id':'test','slot':'snack','servings':1}] for _ in range(7)]
    pantry={'items':[{'name':'Kefir','bought_against':'Kefir','pack_unit':'ml','pack_size':500,'qty':1}]}
    result=week.summarize(doc,foods,pantry)
    lines={l['name']:l for l in result['shopping']}
    assert lines['Kefir']['amount']==2333.33 and lines['Kefir']['buy']==1833.33
    assert lines['Masło orzechowe']['amount']==350
    assert lines['Jaja']['amount']==35 and lines['Jaja']['unit']=='szt'
    assert lines['Owoce do wyboru']['choice_required'] and lines['Owoce do wyboru']['buy'] is None
    assert lines['Owoce do wyboru']['known_amount']==700  # one fruit allowance, not each alternative
    assert lines['Orzechy']['amount'] is None
    assert result['week']['kcal']['value'] is None
    # One remaining unknown portion must not be disguised by the known portion.
    r['ingredients'].append({'name':'Masło orzechowe','grams':None})
    assert next(l for l in week.summarize(doc,foods,pantry)['shopping'] if l['name']=='Masło orzechowe')['buy'] is None
    edited=week.edited(doc,copy.deepcopy(doc),foods)
    assert edited['recipes'][0]['ingredients']==r['ingredients']
    for extra in [{'amount':-1,'unit':'ml'},{'amount':float('nan'),'unit':'ml'},
                  {'amount':10,'unit':'l'},{'choices':'Truskawki'},{'choices':[]},
                  {'quantity_note':42}]:
        bad=copy.deepcopy(doc);bad['recipes'][0]['ingredients'][0].update(extra)
        try:week.validate(bad,foods)
        except week.WeekError:pass
        else:raise AssertionError('Invalid quantity metadata accepted')
    print('OK: explicit draft quantities, units, stock, unresolved alternatives, unknowns and save preservation')

if __name__=='__main__':main()
