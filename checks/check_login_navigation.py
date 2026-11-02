#!/usr/bin/env python3
"""Acceptance: navigate only after a saved session; no loop on cookie failure."""
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parent.parent
js=r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('site/login.js','utf8');
async function scenario(confirmations, remember=false) {
 const elements=Object.fromEntries(['login-status','retry-login','google-signin'].map(id=>[id,{textContent:'',hidden:true}]));
 const navigations=[];let callback,post=false,checks=0;
 const context={document:{getElementById:id=>elements[id],createElement:()=>({}),head:{append:script=>script.onload()}},
  location:{replace:path=>navigations.push(path),reload:()=>{}},setTimeout:fn=>fn(),
  google:{accounts:{id:{initialize:options=>callback=options.callback,renderButton:()=>{}}}},
  fetch:async (path,options)=>{
   if(path==='/api/auth/session'){
    if(post)checks++;
    return {ok:true,json:async()=>({authenticated:post?confirmations.shift()??false:remember})};
   }
   if(path==='/api/auth/config')return {ok:true,json:async()=>({configured:true,client_id:'test',nonce:'test'})};
   assert.equal(path,'/api/auth/google');assert.equal(options.credentials,'include');post=true;
   return {ok:true,json:async()=>({authenticated:true})};
  }};
 vm.createContext(context);vm.runInContext(source,context);
 for(let i=0;i<12;i++)await Promise.resolve();
 if(remember){assert.deepEqual(navigations,['/site/plan.html']);assert.equal(callback,undefined);return;}
 assert.equal(typeof callback,'function');
 await callback({credential:'test-only'});
 if(confirmations.succeed){assert.deepEqual(navigations,['/site/plan.html']);assert(checks>=1);}
 else{assert.equal(navigations.length,0);assert.equal(elements['retry-login'].hidden,false);assert(elements['login-status'].textContent.includes('zapamiętać'));}
}
async function temporaryFailure() {
 const navigations=[];
 const context={window:{fetch:async()=>({ok:false,status:503,json:async()=>({error:'temporary'})})},
  location:{hostname:'app.example.test',origin:'https://app.example.test',href:'https://app.example.test/site/plan.html',replace:path=>navigations.push(path)},URL};
 vm.createContext(context);vm.runInContext(fs.readFileSync('site/common.js','utf8'),context);
 for(let i=0;i<12;i++)await Promise.resolve();
 assert.equal(navigations.length,0,'Temporary service failure must not sign the user out');
}
(async()=>{
 await temporaryFailure();
 const delayed=[false,false,true];delayed.succeed=true;await scenario(delayed);
 await scenario([false,false,false,false,false]);
 await scenario([],true);
 console.log('OK: existing session skips Google; delayed cookie is confirmed; blocked cookie never redirects.');
})().catch(error=>{console.error(error);process.exit(1)});
'''
subprocess.run(['node','-e',js],cwd=ROOT,check=True)
