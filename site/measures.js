// Shared household-measure conversions. Exposes window.household(ref, qty) -> string ("" if none).
(function(){
  const SP_TBSP=['łyżka','łyżki','łyżek','łyżki'];
  const SP_TSP=['łyżeczka','łyżeczki','łyżeczek','łyżeczki'];
  const SZK=['szklanka','szklanki','szklanek','szklanki'];
  const PUSZKA=['puszka','puszki','puszek','puszki'];
  function r5(n){return Math.round(n*2)/2;}
  function plForm(n,f){
    if(Math.abs(n-0.5)<1e-9)return '½ '+f[3];
    const whole=Math.floor(n+1e-9), isHalf=Math.abs(n-whole-0.5)<1e-9;
    if(isHalf)return (whole>0?whole:'')+'½ '+f[1];
    if(whole===1)return '1 '+f[0];
    if(whole>=2&&whole<=4)return whole+' '+f[1];
    return whole+' '+f[2];
  }
  function quarterForm(n,f){
    n=Math.round(n*4)/4; if(n<=0)return null;
    const whole=Math.floor(n+1e-9), fr=n-whole;
    const fs={0:'',0.25:'¼',0.5:'½',0.75:'¾'}[Math.round(fr*100)/100]||'';
    const numStr=(whole>0?whole:'')+fs;
    let form; if(Math.abs(n-1)<1e-9)form=f[0]; else if(fr>1e-9)form=f[3]; else if(whole>=2&&whole<=4)form=f[1]; else form=f[2];
    return numStr+' '+form;
  }
  function spoonAmt(amt,perTbsp,perTsp){
    let t=amt/perTbsp;
    if(r5(t)>=1)return plForm(r5(t),SP_TBSP);
    let ts=r5(amt/perTsp);
    return ts<=0?'szczypta':plForm(ts,SP_TSP);
  }
  const ML=q=>spoonAmt(q,15,5);
  const PASTE=q=>spoonAmt(q,18,6);
  const DRY=(tb,ts)=>q=>spoonAmt(q,tb,ts);
  const PIECE=(g,f,whole)=>q=>{let n=q/g; n=whole?Math.max(1,Math.round(n)):Math.max(0.5,r5(n)); return plForm(n,f);};
  const GLASS=(g,f)=>q=>quarterForm(q/g,f);
  const CM=g=>q=>'kawałek ~'+Math.max(1,Math.round(q/g))+' cm';
  const HANDFUL=()=>'garść';
  const CONV={
    soy_sauce_light:ML,soy_sauce_dark:ML,fish_sauce:ML,oil_rapeseed:ML,sesame_oil:ML,rice_vinegar:ML,
    coconut_water:GLASS(250,SZK),coconut_milk:GLASS(400,PUSZKA),jasmine_rice:GLASS(200,SZK),
    oyster_sauce:PASTE,tomato_paste:PASTE,gochujang:PASTE,doenjang:PASTE,doubanjiang:PASTE,tamarind_paste:PASTE,
    sesame_paste:PASTE,red_curry_paste:PASTE,green_curry_paste:PASTE,massaman_paste:PASTE,panang_paste:PASTE,
    tom_yum_paste:PASTE,chili_oil:PASTE,dashi:PASTE,
    sugar:DRY(12,4),potato_starch:DRY(9,3),flour:DRY(9,3),curry_powder:DRY(6,2),gochugaru:DRY(8,3),
    dried_chili:DRY(3,1),black_pepper:DRY(7,2.3),coriander_seed:DRY(6,2),sichuan_pepper:DRY(6,2),
    sesame_seeds:DRY(9,3),peanuts:DRY(9,3),cashews:DRY(9,3),
    garlic:PIECE(3,['ząbek','ząbki','ząbków','ząbka'],true),
    shallot:PIECE(25,['szalotka','szalotki','szalotek','szalotki']),
    onion:PIECE(110,['cebula','cebule','cebul','cebuli']),
    spring_onion:PIECE(15,['łodyga','łodygi','łodyg','łodygi']),
    chili:PIECE(10,['papryczka','papryczki','papryczek','papryczki']),
    lemongrass:PIECE(15,['łodyga','łodygi','łodyg','łodygi']),
    lime:PIECE(70,['limonka','limonki','limonek','limonki']),
    carrot:PIECE(75,['marchewka','marchewki','marchewek','marchewki']),
    potato:PIECE(100,['ziemniak','ziemniaki','ziemniaków','ziemniaka']),
    sweet_potato:PIECE(200,['batat','bataty','batatów','batata']),
    bell_pepper:PIECE(150,['papryka','papryki','papryk','papryki']),
    tomato:PIECE(100,['pomidor','pomidory','pomidorów','pomidora']),
    cucumber:PIECE(120,['ogórek','ogórki','ogórków','ogórka']),
    kaffir_lime_leaves:PIECE(0.3,['liść','liście','liści','liścia'],true),
    bay_leaf:PIECE(0.5,['liść','liście','liści','liścia'],true),
    star_anise:PIECE(1,['gwiazdka','gwiazdki','gwiazdek','gwiazdki'],true),
    cinnamon:PIECE(3,['laska','laski','lasek','laski'],true),
    clove:PIECE(0.1,['goździk','goździki','goździków','goździka'],true),
    ginger:CM(5),galangal:CM(5),
    basil:HANDFUL,coriander_fresh:HANDFUL,bean_sprouts:HANDFUL,spinach:HANDFUL,
  };
  window.CONV=CONV;
  window.household=function(ref,qty){const f=CONV[ref];if(!f)return"";try{const s=f(qty);return s||"";}catch(e){return"";}};
})();
