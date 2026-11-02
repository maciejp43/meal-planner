#!/usr/bin/env python3
"""Hosted acceptance: cryptographic Google claims and private API boundaries."""
import base64
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import threading
import time
import urllib.error
import urllib.request
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'scripts'))
import cloud_auth as auth
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from google.auth import crypt, jwt, exceptions
from google.oauth2.id_token import verify_oauth2_token


def main():
    env={'OWNER_EMAIL':'owner@example.test','GOOGLE_CLIENT_ID':'test-client.apps.googleusercontent.com','SESSION_SECRET':'test-only-secret-'*4}
    with patch.dict(os.environ,env):
        private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        pem=private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
        public=private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
        signer=crypt.RSASigner.from_string(pem,key_id='test-key')
        class CertResponse:
            status=200
            data=json.dumps({'test-key':public.decode()}).encode()
        verify=lambda token,audience:verify_oauth2_token(token,lambda *a,**kw:CertResponse(),audience)
        claims={'iss':'https://accounts.google.com','aud':env['GOOGLE_CLIENT_ID'],'sub':'owner-id',
                'email':env['OWNER_EMAIL'],'email_verified':True,'nonce':'test-nonce','iat':int(time.time()),'exp':int(time.time())+3600}
        def signed(values):return jwt.encode(signer,values).decode()
        identity=auth.verify_identity(signed(claims),'test-nonce',verify)
        assert identity['email']==env['OWNER_EMAIL']
        for change in [{'email':'stranger@example.test'},{'email_verified':False},{'aud':'different-client'},
                       {'iss':'https://attacker.invalid'},{'exp':int(time.time())-100},{'nonce':'wrong-nonce'}]:
            try:auth.verify_identity(signed({**claims,**change}),'test-nonce',verify)
            except (ValueError, exceptions.GoogleAuthError):pass
            else:raise AssertionError('Disallowed identity accepted: '+str(change))
        broken=signed(claims).split('.');broken[1]=base64.urlsafe_b64encode(json.dumps({**claims,'email':'stranger@example.test'}).encode()).decode().rstrip('=')
        try:auth.verify_identity('.'.join(broken),'test-nonce',verify)
        except (ValueError, exceptions.GoogleAuthError):pass
        else:raise AssertionError('Forged JWT accepted')
        token=auth.serializer('session').dumps(identity)
        assert auth.session(auth.SESSION_COOKIE+'='+token)['sub']=='owner-id'
        assert auth.session(auth.SESSION_COOKIE+'='+token+'tampered') is None
        with patch('itsdangerous.timed.time.time',return_value=time.time()+auth.MAX_AGE+10):
            assert auth.session(auth.SESSION_COOKIE+'='+token) is None
        assert auth.same_origin('https://app.example','app.example')
        assert not auth.same_origin('https://other.example','app.example')
        assert not auth.same_origin(None,'app.example')
        spec=importlib.util.spec_from_file_location('cloud_entry',ROOT/'api/index.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        from http.server import ThreadingHTTPServer
        server=ThreadingHTTPServer(('127.0.0.1',0),module.handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        def req(path,body=None,headers=None):
            request=urllib.request.Request(f'http://127.0.0.1:{server.server_port}'+path,data=json.dumps(body).encode() if body is not None else None,headers=headers or {})
            try:
                with urllib.request.urlopen(request) as result:return result.status,json.load(result)
            except urllib.error.HTTPError as error:return error.code,json.load(error)
        try:
            with patch.object(module.store,'transaction',side_effect=AssertionError('Anonymous request reached database')):
                for path in ['/api/pantry','/api/week','/data/pantry.json','/api/export','/api/index?route=/data/pantry.json']:
                    assert req(path)[0]==401
                assert req('/api/pantry/qty',{'id':'anything','qty':1})[0]==403
                assert req('/api/pantry/qty',{'id':'anything','qty':1},{'Origin':'https://stranger.example'})[0]==403
                assert req('/api/auth/session')[1]['authenticated'] is False
                assert req('/api/auth/config')[1]['configured'] is True
        finally:server.shutdown();server.server_close();thread.join()
    print('OK: signed Google claims, owner restriction, expiry, nonce, tampering and anonymous/cross-origin API boundaries.')

if __name__=='__main__':main()
