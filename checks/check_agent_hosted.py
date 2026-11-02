#!/usr/bin/env python3
"""Real isolated-DB HTTP flow and concurrent retries. Never writes production documents."""
import copy
import importlib.util
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import urllib.request
import urllib.error
from check_agent_api import fixture, plan, product
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'scripts'))
import agent_api as A
import cloud_store as store
import cloud_auth as auth


def main():
    env=os.environ.get('MEAL_CLOUD_TEST_ENV')
    if not env:
        print('SKIP: agent HTTP checks need MEAL_CLOUD_TEST_ENV, using an isolated test schema only.');return
    from cloud_admin import load_env
    load_env(env)
    import psycopg
    from psycopg import sql
    schema='agent_test_'+uuid4().hex;original=store.connection
    with original() as conn:conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
    def isolated():
        c=original();c.execute(sql.SQL('SET LOCAL search_path TO {}').format(sql.Identifier(schema)));return c
    store.connection=isolated
    server=None
    try:
        store.seed()
        with store.transaction(True) as docs:docs.clear();docs.update(fixture())
        spec=importlib.util.spec_from_file_location('agent_hosted_entry',ROOT/'api/index.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with patch.dict(os.environ,{'OWNER_EMAIL':'owner@example.test','SESSION_SECRET':'isolated-agent-test-secret-'*3,'APP_ORIGIN':'https://app.example.test'}):
            cookie=auth.SESSION_COOKIE+'='+auth.serializer('session').dumps({'email':'owner@example.test','sub':'owner'})
            server=ThreadingHTTPServer(('127.0.0.1',0),module.handler)
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            def req(path,body=None,token=None,owner=False,origin=None):
                headers={'Host':'app.example.test','Content-Type':'application/json'}
                if owner:headers.update(Cookie=cookie,Origin='https://app.example.test')
                if token:headers['Authorization']='Bearer '+token
                if origin:headers['Origin']=origin
                request=urllib.request.Request(f'http://127.0.0.1:{server.server_port}'+path,headers=headers,data=json.dumps(body).encode() if body is not None else None)
                try:r=urllib.request.urlopen(request,timeout=30)
                except urllib.error.HTTPError as e:r=e
                with r:return r.status,json.load(r)
            assert req('/api/agent/context')[0]==401
            assert req('/api/agent/context',token='invalid')[0]==401
            status,key=req('/api/agent-keys/create',{'name':'Test Instinct'},owner=True);assert status==200
            token=key['token']
            assert req('/api/agent-keys',token=token)[0]==401
            assert req('/api/export',token=token)[0]==401
            assert req('/data/pantry.json',token=token)[0]==401
            assert req('/api/pantry/qty',{'id':'x','qty':3},token=token,origin='https://app.example.test')[0]==401
            status,ctx=req('/api/agent/context',token=token);assert status==200 and ctx['defaults']['days']==4
            assert 'ask' in ctx['instructions'].lower() and ctx['contract']['post']
            assert len(req('/api/agent/meals',token=token)[1]['meals'])==2
            assert req('/api/agent/recipes/shake',token=token)[1]['recipe']['ingredients'][0]['amount']==30
            assert len(req('/api/agent/template?start=2026-11-02&days=9',token=token)[1]['plan']['entries'])==9
            assert req('/api/agent/recipes/absent',token=token)[0]==404
            assert req('/api/agent/shopping/preview',{'plan':plan(6)},token=token)[1]['ready']
            assert req('/api/agent/shopping/preview',{'plan':plan()},token=token,origin='https://evil.example')[0]==403
            def payload(**values):
                c=req('/api/agent/context',token=token)[1]
                return dict(instruction_version=c['instruction_version'],state_version=c['state_version'],request_id=str(uuid4()),**values)
            saved=payload(plan=plan(6))
            assert req('/api/agent/plans/save',saved,token=token)[0]==200
            stale={**saved,'request_id':str(uuid4())}
            assert req('/api/agent/plans/save',stale,token=token)[1]['code']=='stale_state'
            assert req('/api/agent/plans/save',{**saved,'instruction_version':'old'},token=token)[1]['code']=='instructions_outdated'
            assert req('/api/agent/plans/save',saved,token=token)[1]['replayed']
            receipt=payload(items=[product('Masło orzechowe','g',500),product('Kefir','ml',1000),product('Truskawki','g',500)],confirmed_by_user=True)
            # Two requests race under the database row lock; only one receipt is applied.
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:req('/api/agent/purchases/record',receipt,token=token),range(2)))
            assert all(code==200 for code,_ in results)
            assert sorted(d['replayed'] for _,d in results)==[False,True]
            assert len(req('/api/agent/pantry',token=token)[1]['items'])==3
            conflict=copy.deepcopy(receipt);conflict['items'][0]['packs']=2
            assert req('/api/agent/purchases/record',conflict,token=token)[1]['code']=='request_id_conflict'
            c=payload(plan_id='four-days',entry_id='meal-0')
            assert req('/api/agent/cooking/preview',c,token=token)[1]['ready']
            status,cooked=req('/api/agent/cooking/record',c,token=token);assert status==200
            assert req('/api/agent/cooking/record',c,token=token)[1]['replayed']
            pantry=req('/api/agent/pantry',token=token)[1]
            pb=next(i for i in pantry['items'] if i['bought_against']=='Masło orzechowe');assert pb['remaining']==470
            assert req('/api/pantry',owner=True)[1]['document']['items'][0]['remaining']==470
            assert req('/api/agent/meals/eat',payload(plan_id='four-days',entry_id='meal-0'),token=token)[0]==200
            assert req('/api/agent/batches',token=token)[1]['batches'][0]['remaining_servings']==0
            assert req('/api/agent/pantry',token=token)[1]['items'][0]['remaining']==470
            before=copy.deepcopy(req('/api/agent/pantry',token=token)[1]['items'])
            bad=payload(recipe_id='shake',servings=100,choices={'Owoce':'Truskawki'})
            status,error=req('/api/agent/cooking/record',bad,token=token)
            assert status==409 and error['ask_user']
            assert req('/api/agent/pantry',token=token)[1]['items']==before
            history=req('/api/agent/events',token=token)[1]['events'];assert len(history)==4
            status,undo=req('/api/agent/events/undo',payload(event_id=history[0]['id']),token=token);assert status==200
            assert req('/api/agent/batches',token=token)[1]['batches'][0]['remaining_servings']==1
            assert req('/api/agent-keys/revoke',{'id':key['id']},owner=True)[0]==200
            assert req('/api/agent/context',token=token)[0]==401
            assert req('/api/agent/plans',owner=True)[0]==200
            # Independent connection confirms durable state, including request ledger and revocation.
            with store.transaction() as docs:
                assert len(docs[A.STATE]['events'])==5
                assert docs['agent_access.json']['keys'][0]['revoked']
                assert docs['pantry.json']['items'][0]['remaining']==470
        print('OK: isolated hosted agent HTTP happy path, scopes, origin checks, concurrent retry, rollback, persistence and revocation')
    finally:
        if server:server.shutdown();server.server_close()
        store.connection=original
        with original() as conn:conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))

if __name__=='__main__':main()
