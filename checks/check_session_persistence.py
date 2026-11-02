#!/usr/bin/env python3
"""Acceptance: browser restart, split headers, rolling expiry and logout."""
import http.client
import http.cookiejar
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import urllib.request
import urllib.response
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'scripts'))
import cloud_auth as auth
from http.server import ThreadingHTTPServer


def main():
    spec=importlib.util.spec_from_file_location('session_entry',ROOT/'api/index.py')
    entry=importlib.util.module_from_spec(spec);spec.loader.exec_module(entry)
    identity={'email':'owner@example.test','sub':'owner-id'}
    with patch.dict(os.environ,{'OWNER_EMAIL':identity['email'],'SESSION_SECRET':'test-only-secret-'*4,
                               'GOOGLE_CLIENT_ID':'test-client','APP_ORIGIN':'https://app.example.test'}):
        server=ThreadingHTTPServer(('127.0.0.1',0),entry.handler)
        worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
        def request(path,body=None,cookies=()):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port)
            conn.putrequest('POST' if body is not None else 'GET',path,skip_host=True)
            conn.putheader('Host','app.example.test');conn.putheader('Origin','https://app.example.test')
            for cookie in cookies:conn.putheader('Cookie',cookie)
            blob=json.dumps(body).encode() if body is not None else None
            if blob:conn.putheader('Content-Length',str(len(blob)))
            conn.endheaders(blob);response=conn.getresponse()
            status=response.status;headers=response.headers;data=json.loads(response.read());conn.close()
            return status,headers,data
        try:
            _,headers,_=request('/api/auth/config')
            nonce_cookie=headers['Set-Cookie'].split(';',1)[0]
            with patch.object(auth,'verify_identity',return_value=identity):
                code,headers,_=request('/api/auth/google',{'credential':'test-only'},[nonce_cookie])
            assert code==200
            assert len(headers.get_all('Set-Cookie'))==1, 'Sign-in must deliver one unambiguous cookie'
            # Use a standard browser-style persistent cookie jar, not a hand-built dictionary.
            with tempfile.TemporaryDirectory() as directory:
                jar=http.cookiejar.MozillaCookieJar(str(Path(directory)/'cookies.txt'))
                url='https://app.example.test/api/auth/google'
                jar.extract_cookies(urllib.response.addinfourl(io.BytesIO(),headers,url),urllib.request.Request(url))
                cookie=next(iter(jar))
                assert cookie.name==auth.SESSION_COOKIE and cookie.secure and cookie.has_nonstandard_attr('HttpOnly')
                assert not cookie.discard and cookie.expires > time.time()+89*86400
                assert cookie.get_nonstandard_attr('SameSite')=='Lax'
                jar.save()
                reopened=http.cookiejar.MozillaCookieJar(jar.filename);reopened.load()
                browser_request=urllib.request.Request('https://app.example.test/api/auth/session')
                reopened.add_cookie_header(browser_request)
                session_cookie=browser_request.get_header('Cookie')
                for fields in ([nonce_cookie+'; '+session_cookie],[nonce_cookie,session_cookie],
                               ['g_state={"i_l":0}; '+nonce_cookie+'; '+session_cookie],
                               [nonce_cookie,'g_state={"i_l":0}',session_cookie]):
                    code,renewed,data=request('/api/auth/session',cookies=fields)
                    assert code==200 and data['authenticated'] is True
                    assert len(renewed.get_all('Set-Cookie'))==1
                # A returning owner near expiry gets a fresh 90 days, not the old timestamp.
                with patch('itsdangerous.timed.time.time',return_value=time.time()-89*86400):
                    old=auth.serializer('session').dumps(identity)
                _,renewed,data=request('/api/auth/session',cookies=[auth.SESSION_COOKIE+'='+old])
                assert data['authenticated'] is True
                new_token=auth.cookies(renewed['Set-Cookie'])[auth.SESSION_COOKIE]
                with patch('itsdangerous.timed.time.time',return_value=time.time()+2*86400):
                    assert auth.session(auth.SESSION_COOKIE+'='+old) is None
                    assert auth.session(auth.SESSION_COOKIE+'='+new_token)['sub']==identity['sub']
                _,cleared,_=request('/api/auth/logout',{},[session_cookie])
                assert 'Max-Age=0' in cleared['Set-Cookie']
                reopened.extract_cookies(urllib.response.addinfourl(io.BytesIO(),cleared,url),urllib.request.Request(url))
                req=urllib.request.Request('https://app.example.test/api/auth/session');reopened.add_cookie_header(req)
                _,_,data=request('/api/auth/session',cookies=[req.get_header('Cookie','')])
                assert data['authenticated'] is False
            assert auth.cookies(auth.SESSION_COOKIE+'=one; '+auth.SESSION_COOKIE+'=two') == {}
            for cookies in ([],[auth.SESSION_COOKIE+'=invalid']):
                _,headers,data=request('/api/auth/session',cookies=cookies)
                assert not data['authenticated'] and headers.get_all('Set-Cookie') is None
        finally:server.shutdown();server.server_close();worker.join()
    print('OK: browser restart, combined/split cookies, 90-day renewal, expiry and logout.')

if __name__=='__main__':main()
