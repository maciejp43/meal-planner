#!/usr/bin/env python3
"""Opt-in real Postgres check; all writes are isolated in a disposable schema."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
from uuid import uuid4
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import urllib.request
import urllib.error
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'scripts'))
import cloud_store as store


def main():
    env_file=os.environ.get('MEAL_CLOUD_TEST_ENV')
    if not env_file:
        print('SKIP: cloud database check requires MEAL_CLOUD_TEST_ENV (isolated test schema only).')
        return
    from cloud_admin import load_env
    load_env(env_file)
    import psycopg
    from psycopg import sql
    schema='meal_test_'+uuid4().hex
    original=store.connection
    with original() as conn:conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
    def isolated():
        conn = psycopg.connect(os.environ['DATABASE_URL'], connect_timeout=10)
        conn.execute(sql.SQL('SET LOCAL search_path TO {}').format(sql.Identifier(schema)))
        return conn
    store.connection=isolated
    try:
        assert store.seed()
        with store.transaction(True) as documents:
            documents['test.json']={'a':0,'b':0}
        assert store.seed() is False
        with store.transaction() as documents:assert documents['test.json']=={'a':0,'b':0}
        try:
            with store.transaction(True) as documents:
                documents['test.json']['a']=100
                documents['second.json']={'bad':True}
                raise ValueError('forced failure')
        except ValueError:pass
        with store.transaction() as documents:
            assert documents['test.json']['a']==0 and 'second.json' not in documents
        errors=[]
        def update(key):
            try:
                with store.transaction(True) as documents:documents['test.json'][key]+=1
            except Exception as error:errors.append(error)
        threads=[threading.Thread(target=update,args=(key,)) for key in ('a','b')]
        for thread in threads:thread.start()
        for thread in threads:thread.join()
        assert not errors, errors
        with store.transaction() as documents:assert documents['test.json']=={'a':1,'b':1}
        # Full hosted path on the isolated database: sign in, edit, reload, sign out.
        import cloud_auth as auth
        spec=importlib.util.spec_from_file_location('cloud_storage_entry',ROOT/'api/index.py')
        entry=importlib.util.module_from_spec(spec);spec.loader.exec_module(entry)
        with patch.dict(os.environ,{'OWNER_EMAIL':'owner@example.test','GOOGLE_CLIENT_ID':'test-client',
                                    'SESSION_SECRET':'test-only-secret-'*4,'APP_ORIGIN':'https://app.example.test'}):
            server=ThreadingHTTPServer(('127.0.0.1',0),entry.handler)
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            jar={}
            def request(path,body=None):
                headers={'Host':'app.example.test','Origin':'https://app.example.test','Cookie':'; '.join(f'{k}={v}' for k,v in jar.items())}
                req=urllib.request.Request(f'http://127.0.0.1:{server.server_port}'+path,
                    data=json.dumps(body).encode() if body is not None else None,headers=headers)
                try:response=urllib.request.urlopen(req)
                except urllib.error.HTTPError as error:response=error
                with response:
                    for cookie in response.headers.get_all('Set-Cookie',[]):jar.update(auth.cookies(cookie))
                    return response.status,json.load(response)
            try:
                assert request('/api/pantry')[0]==401
                assert request('/api/pantry/qty',{'id':'any','qty':1})[0]==401
                assert request('/api/auth/google',{'credential':'invalid'})[0]==403
                assert request('/api/auth/config')[1]['configured'] is True
                with patch.object(auth,'verify_identity',return_value={'email':'owner@example.test','sub':'owner-id'}):
                    assert request('/api/auth/google',{'credential':'test-only-google-result'})[0]==200
                assert request('/api/auth/session')[1]['authenticated'] is True
                code,pantry=request('/api/pantry');assert code==200
                item=pantry['document']['items'][0];qty=item['qty']+1
                assert request('/api/pantry/qty',{'id':item['id'],'qty':qty})[0]==200
                reloaded=request('/data/pantry.json')[1]
                assert next(row for row in reloaded['items'] if row['id']==item['id'])['qty']==qty
                assert request('/api/week')[0]==200
                assert request('/api/export')[1]['pantry.json']==reloaded
                assert request('/api/auth/logout',{})[0]==200
                assert request('/api/pantry')[0]==401
            finally:server.shutdown();server.server_close();worker.join()
        print('OK: Postgres cold reads, concurrency, rollback, idempotent seed and hosted sign-in/edit/reload/logout path.')
    finally:
        store.connection=original
        with original() as conn:conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))

if __name__=='__main__':main()
