#!/usr/bin/env python3
"""Daily usability criteria: correct a recorded product without losing its stock link."""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'scripts'))
import serve
import pantry_model
import week


def main():
    old_data = serve.DATA
    with tempfile.TemporaryDirectory(prefix='pantry-edit-check-') as tmp:
        serve.DATA = Path(tmp)
        path = serve.DATA/'pantry.json'
        pantry = {'updated_at':None, 'staples':[{'id':'milk','name':'Mleko','aliases':['milk']}],
                  'purchase_preferences':{'Mleko':True}, 'items':[
                      {'id':'milk-pack','name':'Milk','bought_against':'milk','pack_size':500,
                       'pack_unit':'ml','qty':2,'shop':'frisco','cel':None,'set':None,'added_at':'2026-11-01'}]}
        serve.write_json(path,pantry)
        payload = {'id':'milk-pack','name':'Milk 1 l','bought_against':'Mleko','pack_size':1000,
                   'pack_unit':'ml','qty':3,'shop':'frisco'}
        try:
            serve.pantry_edit(payload)
            saved = json.loads(path.read_text())
            assert len(saved['items'])==1 and saved['items'][0]['id']=='milk-pack'
            assert saved['items'][0]['name']=='Milk 1 l'
            assert pantry_model.stock(saved)[('Mleko','ml')]==3000
            assert pantry_model.buy_self(saved,'milk'), 'product correction must preserve purchase choice'
            assert saved['items'][0]['added_at']=='2026-11-01'
            for mutation in [{'qty':1.5},{'qty':-1},{'qty':True},{'pack_size':0},
                             {'pack_size':float('nan')},{'pack_size':float('inf')},
                             {'pack_unit':'litres'},{'shop':'unknown'},{'name':''},{'bought_against':None}]:
                before=path.read_bytes()
                try:serve.pantry_edit({**payload,**mutation})
                except serve.ApiError:pass
                else:raise AssertionError('Invalid edit accepted: '+str(mutation))
                assert path.read_bytes()==before, 'invalid edit must leave disk unchanged'
            serve.pantry_edit({**payload,'qty':0})
            view=serve.pantry_read()
            assert view['staples'][0]['products'][0]['qty']==0
            assert view['staples'][0]['buy_self']
            serve.pantry_edit({**payload,'qty':4})
            assert json.loads(path.read_text())['items'][0]['qty']==4
            custom = json.loads(path.read_text())
            custom['items'][0].update(shop='Biedronka',remaining=3700)
            serve.write_json(path,custom)
            serve.pantry_edit({**payload,'qty':4,'name':'Poprawiona nazwa','shop':'Biedronka'})
            saved = json.loads(path.read_text())['items'][0]
            assert saved['shop']=='Biedronka' and saved['remaining']==3700
            assert not list(serve.DATA.glob('*.tmp'))
        finally:serve.DATA=old_data
    print('OK: product corrections preserve identity/preferences; invalid fields never write; zero/refill persists.')


if __name__=='__main__':main()
