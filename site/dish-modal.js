// Reusable dish detail modal (same look as the Menu page). Needs window.MEAL_DATA
// (from data.js) and window.household / window.CONV (from measures.js).
// Use: openDishModal("bo-kho").
(function(){
  const FLAGS={vietnam:"🇻🇳",thailand:"🇹🇭",china:"🇨🇳",korea:"🇰🇷",japan:"🇯🇵"};
  const CN={vietnam:"Vietnam",thailand:"Thailand",china:"China",korea:"Korea",japan:"Japan"};
  const CSS=`
  .dm-overlay{position:fixed;inset:0;background:rgba(0,0,0,.6);display:none;align-items:flex-start;justify-content:center;z-index:50;padding:30px 16px;overflow:auto}
  .dm-overlay.open{display:flex}
  .dm-modal{background:#171a21;border:1px solid #2a2f3a;border-radius:16px;max-width:760px;width:100%;box-shadow:0 6px 24px rgba(0,0,0,.45)}
  .dm-modal .dm-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;padding:18px 20px;border-bottom:1px solid #2a2f3a}
  .dm-modal h2{margin:0;font-size:22px}
  .dm-modal .dm-en{color:#9aa3b2;font-size:13px}
  .dm-x{background:#252a34;border:1px solid #2a2f3a;color:#e7e9ee;border-radius:10px;width:36px;height:36px;font-size:18px;cursor:pointer;flex:none}
  .dm-hero{position:relative;width:100%;height:300px;overflow:hidden;background:#0b0d11;border-bottom:1px solid #2a2f3a}
  .dm-hero .dm-bg{position:absolute;inset:0;background-size:cover;background-position:center;filter:blur(26px) brightness(.55);transform:scale(1.2)}
  .dm-hero img{position:relative;width:100%;height:100%;object-fit:contain;display:block}
  .dm-modal .dm-pad{padding:18px 20px}
  .dm-metarow{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:16px}
  .dm-m{background:#1e222b;border:1px solid #2a2f3a;border-radius:10px;padding:8px 12px;font-size:13px}
  .dm-m b{display:block;font-size:16px}.dm-m span{color:#9aa3b2;font-size:11px}
  .dm-modal h4{margin:18px 0 8px;font-size:13px;letter-spacing:.6px;text-transform:uppercase;color:#9aa3b2}
  .dm-modal table{width:100%;border-collapse:collapse;font-size:13px}
  .dm-modal th,.dm-modal td{text-align:left;padding:7px 8px;border-bottom:1px solid #2a2f3a}
  .dm-modal th{color:#9aa3b2;font-weight:600;font-size:11px;text-transform:uppercase}
  .dm-modal td.r,.dm-modal th.r{text-align:right}
  .dm-modal .ks{color:#c9a3ff}.dm-modal .fr{color:#7fd1ff}
  .dm-modal tfoot td{font-weight:700;border-top:1px solid #2a2f3a}
  .dm-modal ol.dm-steps{margin:0;padding-left:20px}.dm-modal ol.dm-steps li{margin-bottom:8px}
  .dm-note{color:#9aa3b2;font-size:11px}
  .dm-link{display:inline-block;margin-top:8px;color:#ff7a59}`;

  function ensure(){
    if(document.getElementById("dm-style"))return;
    const s=document.createElement("style");s.id="dm-style";s.textContent=CSS;document.head.appendChild(s);
    const o=document.createElement("div");o.className="dm-overlay";o.id="dm-overlay";
    o.innerHTML='<div class="dm-modal" id="dm-modal"></div>';document.body.appendChild(o);
    o.onclick=e=>{if(e.target.id==="dm-overlay")closeDishModal();};
    document.addEventListener("keydown",e=>{if(e.key==="Escape")closeDishModal();});
  }
  function ING(){return window.MEAL_DATA.ingredients.ingredients;}
  function costPP(ref,qty){const c=ING()[ref];return c?qty*c.unit_price_pln/2:0;}
  function fmt(n){return Number(n).toLocaleString('pl-PL',{minimumFractionDigits:2,maximumFractionDigits:2});}

  function annotate(text,dish){
    const ing=ING(),CONV=window.CONV||{};
    const cand={};
    dish.ingredients.forEach(i=>{
      if(!CONV[i.ref])return;
      const hh=window.household(i.ref,i.qty); if(!hh)return;
      const u=(i.unit==='ml')?'ml':(i.unit==='g')?'g':null; if(!u)return;
      const name=(ing[i.ref]?.name_pl||'').toLowerCase();
      const stems=name.split(/\s+/).filter(w=>w.length>=4).map(w=>w.slice(0,4));
      (cand[i.qty+'|'+u]=cand[i.qty+'|'+u]||[]).push({hh,stems});
    });
    return text.replace(/(\d+(?:[.,]\d+)?)\s?(g|ml)\b/g,(m,num,unit,off,full)=>{
      const q=parseFloat(num.replace(',','.'));const list=cand[q+'|'+unit];if(!list||!list.length)return m;
      let d=[...new Set(list.map(x=>x.hh))];
      if(d.length>1){const after=full.slice(off+m.length,off+m.length+28).toLowerCase().split(/[,;.]|\s\d/)[0];
        const hit=[...new Set(list.filter(x=>x.stems.some(s=>after.includes(s))).map(x=>x.hh))];
        if(hit.length===1)d=hit;else return m;}
      return m+' (≈ '+d[0]+')';
    });
  }

  window.openDishModal=function(id){
    ensure();
    const d=(window.MEAL_DATA.menu.dishes||[]).find(x=>x.id===id);
    if(!d)return;
    const ing=ING(),n=d.nutrition_per_portion;
    let rows="",total=0;
    d.ingredients.forEach(i=>{
      const c=ing[i.ref],cost=costPP(i.ref,i.qty);total+=cost;
      const hh=window.household(i.ref,i.qty);
      const shop=c?(c.shop==="frisco"?'<span class="fr">Frisco</span>':'<span class="ks">Kuchnie Świata</span>'):"?";
      rows+=`<tr><td>${c?c.name_pl:i.ref}${i.note?` <span class="dm-note">(${i.note})</span>`:""}</td>`+
        `<td>${i.qty} ${i.unit}${hh?` <span class="dm-note">(≈ ${hh})</span>`:""}</td><td>${shop}</td><td class="r">${fmt(cost)} zł</td></tr>`;
    });
    const steps=(d.recipe_steps||[]).map(s=>`<li>${annotate(s,d)}</li>`).join("");
    document.getElementById("dm-modal").innerHTML=
      `<div class="dm-head"><div><h2>${FLAGS[d.cuisine]||""} ${d.name}</h2><div class="dm-en">${d.name_en||""} · ${CN[d.cuisine]||d.cuisine}</div></div>`+
      `<button class="dm-x" onclick="closeDishModal()">✕</button></div>`+
      (d.photo?`<div class="dm-hero"><div class="dm-bg" style="background-image:url('${d.photo}')"></div><img src="${d.photo}" alt=""></div>`:"")+
      `<div class="dm-pad"><div class="dm-metarow">`+
        `<div class="dm-m"><b>${fmt(d.price.per_portion_pln)} zł</b><span>za porcję</span></div>`+
        `<div class="dm-m"><b>${n.kcal}</b><span>kcal / porcja</span></div>`+
        `<div class="dm-m"><b>${n.protein_g} g</b><span>białko</span></div>`+
        `<div class="dm-m"><b>${n.carbs_g} g</b><span>węgle</span></div>`+
        `<div class="dm-m"><b>${n.fat_g} g</b><span>tłuszcz</span></div>`+
        `<div class="dm-m"><b>${d.prep_time_min} min</b><span>czas (1 gotowanie)</span></div>`+
        `<div class="dm-m"><b>${d.rating?("⭐ "+d.rating+"/10"):"N/A"}</b><span>moja ocena</span></div>`+
      `</div>`+
      `<h4>Składniki — na 2 porcje</h4>`+
      `<table><thead><tr><th>Składnik</th><th>Ilość</th><th>Sklep</th><th class="r">Koszt/porcję</th></tr></thead>`+
      `<tbody>${rows}</tbody>`+
      `<tfoot><tr><td colspan="3">Razem za porcję (×2 = ${fmt(d.price.per_recipe_pln)} zł na danie)</td><td class="r">${fmt(total)} zł</td></tr></tfoot></table>`+
      `<h4>Przepis krok po kroku</h4><ol class="dm-steps">${steps}</ol>`+
      `<a class="dm-link" href="${d.recipe_link}" target="_blank" rel="noopener">Pełny przepis (źródło) ↗</a></div>`;
    document.getElementById("dm-overlay").classList.add("open");
  };
  window.closeDishModal=function(){const o=document.getElementById("dm-overlay");if(o)o.classList.remove("open");};
})();
