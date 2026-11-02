'use strict';
let state;
const app = document.getElementById('app');
const notice = document.getElementById('notice');
const modal = document.getElementById('stock-editor');
const params = new URLSearchParams(location.search);
let query = params.get('q') || '';
let stockFilter = ['all', 'empty', 'stocked', 'low'].includes(params.get('stock')) ? params.get('stock') : 'all';
let buyingFilter = ['all', 'online', 'self'].includes(params.get('buy')) ? params.get('buy') : 'all';
let queue = Promise.resolve(), pending = 0, saveFailed = false, modalSaving = false;
const drafts = new Map();
const n = value => Number(value).toLocaleString('pl-PL');
const fold = value => value.toLocaleLowerCase('pl').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ł/g, 'l');

async function readPantry() {
  const res = await fetch('/api/pantry', {cache: 'no-store'});
  if (!res.ok) throw Error('Nie udało się odczytać spiżarni. Spróbuj ponownie.');
  return res.json();
}

async function boot() {
  try { state = await readPantry(); shell(); renderRows(); }
  catch (error) {
    app.innerHTML = '<h1>Spiżarnia</h1><p role="alert">Nie udało się wczytać zapasów.</p><button id="retry">Spróbuj ponownie</button>';
    document.getElementById('retry').onclick = boot;
  }
}

function feedback(message, error = false) {
  notice.textContent = message;
  notice.classList.toggle('error-status', error);
}

// Serialize writes, but keep the rest of the workspace interactive. Values being
// typed in a different field survive readback and table refresh.
function write(path, body, draftKey = null, draftValue = null) {
  if (!pending) saveFailed = false;
  pending++;
  feedback('Zapisywanie…');
  const operation = queue.then(async () => {
    try {
      if(path==='agent-adjust') await agentMutation('pantry/adjust',body);
      else await api('pantry/' + path, body);
      if (draftKey && drafts.get(draftKey) === draftValue) drafts.delete(draftKey);
      return true;
    } catch (error) {
      saveFailed = true;
      if (draftKey && drafts.get(draftKey) === draftValue) drafts.delete(draftKey);
      feedback('Nie zapisano: ' + error.message + ' Spróbuj ponownie.', true);
      return false;
    } finally {
      if (pending === 1) {
        try {
          state = await readPantry();
          renderRows();
          if (!saveFailed && pending === 1) feedback('Zapisano');
        } catch (error) { feedback(error.message, true); }
      }
      pending--;
    }
  });
  queue = operation.then(() => undefined, () => undefined);
  return operation;
}

function rememberFilters() {
  const url = new URL(location.href);
  for (const [key, value, fallback] of [['q', query, ''], ['stock', stockFilter, 'all'], ['buy', buyingFilter, 'all']]) {
    if (value === fallback) url.searchParams.delete(key); else url.searchParams.set(key, value);
  }
  history.replaceState(null, '', url);
}

function groups() { return [...state.staples, ...state.lunches]; }
function have(group) { return group.products.reduce((sum, item) => sum + item.qty, 0); }
function matches(group) {
  const text = fold([group.name, ...group.products.map(i => i.name)].join(' '));
  return text.includes(fold(query.trim()))
    && (stockFilter === 'all' || (stockFilter === 'empty' ? have(group) === 0 : stockFilter === 'low' ? group.shortage > 0 : have(group) > 0))
    && (buyingFilter === 'all' || (buyingFilter === 'self' ? group.buy_self : !group.buy_self));
}

function shell() {
  app.innerHTML = `<div class="page-heading"><div><h1>Spiżarnia</h1><p>Edytuj opakowania lub pozostałą ilość po otwarciu. Zaznaczone „Kup” pozwala kupić we Frisco.</p></div><button class="primary" id="new-product">Dodaj produkt</button></div>
    <div class="inventory-tools">
      <div class="inventory-search"><label for="pantry-search">Szukaj składnika lub produktu</label><input id="pantry-search" type="search" placeholder="np. mleko, skyr, pomidor" value="${esc(query)}"></div>
      <label class="buy-filter" for="buy-filter">Zakupy<select id="buy-filter"><option value="all">Wszystkie</option><option value="online">Kup we Frisco</option><option value="self">Kupuję sam</option></select></label>
      <div class="stock-filters" role="group" aria-label="Stan zapasów">${[['all', 'Wszystkie'], ['empty', 'Brak'], ['stocked', 'W domu'], ['low', 'Poniżej min.']].map(([id, label]) => `<button type="button" data-filter="${id}" aria-pressed="${stockFilter === id}">${label} <span id="count-${id}"></span></button>`).join('')}</div>
      <span id="result-count" class="muted" role="status"></span>
    </div>
    <div id="inventory-rows"></div>`;
  document.getElementById('new-product').onclick = () => productEditor();
  document.getElementById('pantry-search').oninput = e => { query = e.target.value; rememberFilters(); renderRows(); };
  const select = document.getElementById('buy-filter');
  select.value = buyingFilter;
  select.onchange = () => { buyingFilter = select.value; rememberFilters(); renderRows(); };
  app.querySelectorAll('[data-filter]').forEach(button => button.onclick = () => {
    stockFilter = button.dataset.filter;
    rememberFilters(); renderRows();
  });
}

function table(items, title, subtitle) {
  if (!items.length) return '';
  return `<section class="inventory-section"><div class="inventory-section-heading"><h2>${title} <span>${items.length}</span></h2><p>${subtitle}</p></div>
    <table class="inventory-table"><caption class="sr-only">${title}</caption>
    <thead><tr><th scope="col">Składnik / produkt</th><th scope="col" class="pack-column">Opakowanie</th><th scope="col" class="qty-column">Stan</th><th scope="col" class="minimum-column">Minimum</th><th scope="col" class="buy-column">Kup</th><th scope="col" class="action-column"><span class="sr-only">Akcje</span></th></tr></thead>
    <tbody>${items.map(groupRows).join('')}</tbody></table></section>`;
}

function groupRows(group) {
  const products = group.products.length ? group.products : [null];
  return products.map((item, index) => {
    const id = item?.id;
    const count = id && drafts.has('qty-' + id) ? drafts.get('qty-' + id) : item?.remaining ?? item?.qty ?? 0;
    const preference = drafts.has('buy-' + group.name) ? drafts.get('buy-' + group.name) : !group.buy_self;
    return `<tr class="inventory-row ${have(group) === 0 ? 'no-stock' : ''}">
      <th scope="row" class="ingredient-cell">${index === 0 ? `<button class="ingredient-name ingredient-settings" data-settings="${esc(group.name)}" title="Kategoria i minimum">${esc(group.name)}</button><span class="stock-kind">${group.fixed ? 'Stałe' : 'Obiad'}</span>` : '<span class="sr-only">' + esc(group.name) + '</span>'}
        ${item ? `<span class="product-name" title="${esc(item.name)}">${esc(item.name)}</span><span class="mobile-pack">${n(item.pack_size)} ${esc(item.pack_unit)} / opak.</span>` : ''}${index === 0 && group.fixed ? `<span class="mobile-minimum">${minimumControl(group)}</span>` : ''}</th>
      <td class="pack-column">${item ? `${n(item.pack_size)} ${esc(item.pack_unit)}` : '<span class="muted">—</span>'}</td>
      <td class="qty-column">${item ? `<input class="quantity-input" type="number" min="0" step="${item.remaining != null?'any':'1'}" inputmode="decimal" value="${esc(count)}" data-quantity="${esc(id)}" data-focus="qty-${esc(id)}" aria-label="Stan ${item.remaining != null?esc(item.pack_unit):'w opakowaniach'}: ${esc(item.name)}"><small>${item.remaining != null?esc(item.pack_unit):'opak.'}</small>` : `<button class="setup-stock" data-add="${esc(group.name)}" aria-label="Ustaw stan: ${esc(group.name)}">0 <span>Ustaw</span></button>`}</td>
      <td class="minimum-column">${index === 0 ? minimumControl(group) : ''}</td>
      <td class="buy-column">${index === 0 ? `<label class="buy-control"><input type="checkbox" data-preference="${esc(group.name)}" data-focus="buy-${esc(group.name)}" aria-label="Kup we Frisco: ${esc(group.name)}" ${preference ? 'checked' : ''}><span class="sr-only">Kup</span></label>` : ''}</td>
      <td class="action-column">${item ? `<button class="quiet" data-edit-product="${esc(id)}" aria-label="Edytuj produkt: ${esc(item.name)}">Edytuj</button>` : ''}${index === 0 ? `<button class="quiet remove-ingredient" data-remove-ingredient="${esc(group.name)}" aria-label="Usuń składnik: ${esc(group.name)}" title="Usuń ze spiżarni"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7"/></svg><span class="sr-only">Usuń</span></button>` : ''}</td>
    </tr>`;
  }).join('');
}

function renderRows() {
  const active = document.activeElement;
  const focusKey = active?.dataset.focus;
  const scrollY = window.scrollY;
  const all = groups();
  for (const [id, count] of [['all', all.length], ['empty', all.filter(g => !have(g)).length], ['stocked', all.filter(g => have(g)).length], ['low', all.filter(g => g.shortage > 0).length]]) {
    document.getElementById('count-' + id).textContent = count;
  }
  app.querySelectorAll('[data-filter]').forEach(button => button.setAttribute('aria-pressed', String(stockFilter === button.dataset.filter)));
  const staples = state.staples.filter(matches), lunches = state.lunches.filter(matches);
  document.getElementById('result-count').textContent = `${staples.length + lunches.length} z ${all.length} składników`;
  const visible = [...staples, ...lunches];
  document.getElementById('inventory-rows').innerHTML = state.categories.map(category => {
    const rows = visible.filter(group => group.category === category).sort((a,b) => a.name.localeCompare(b.name, 'pl'));
    return table(rows, category, '');
  }).join('') + (!visible.length ? '<div class="empty-results"><h2>Brak pasujących składników</h2><button id="clear-filters">Wyczyść wyszukiwanie i filtry</button></div>' : '');
  const reset = document.getElementById('clear-filters');
  if (reset) reset.onclick = () => { query = ''; stockFilter = 'all'; buyingFilter = 'all'; rememberFilters(); shell(); renderRows(); document.getElementById('pantry-search').focus(); };
  app.querySelectorAll('[data-preference]').forEach(input => input.onchange = () => {
    const key = 'buy-' + input.dataset.preference;
    drafts.set(key, input.checked);
    write('preference', {name: input.dataset.preference, buy_self: !input.checked}, key, input.checked);
  });
  app.querySelectorAll('[data-quantity]').forEach(input => {
    input.oninput = () => { drafts.set('qty-' + input.dataset.quantity, input.value); input.setCustomValidity(''); input.removeAttribute('aria-invalid'); };
    input.onblur = () => {
      const qty = Number(input.value);
      const item = state.document.items.find(i => i.id === input.dataset.quantity);
      if (input.value === '' || !Number.isFinite(qty) || qty < 0 || (item.remaining==null && !Number.isSafeInteger(qty))) {
        input.setCustomValidity('Wpisz poprawną ilość, minimum 0; opakowania muszą być całkowite.');
        input.setAttribute('aria-invalid', 'true'); input.reportValidity();
        feedback('Nie zapisano ilości. Wpisz poprawną ilość, minimum 0; opakowania muszą być całkowite.', true);
        return;
      }
      if (!pending && qty === (item.remaining ?? item.qty)) { drafts.delete('qty-' + item.id); return; }
      if (item.remaining != null) {
        write('agent-adjust',{item_id:item.id,remaining:qty,unit:item.pack_unit,reason:'Ręczna korekta w spiżarni'},'qty-'+item.id,input.value);
      } else write('qty', {id: item.id, qty}, 'qty-' + item.id, input.value);
    };
    input.onkeydown = e => {
      if (e.key === 'Enter') { e.preventDefault(); input.blur(); }
      if (e.key === 'Escape') { drafts.delete('qty-' + input.dataset.quantity); renderRows(); }
    };
  });
  app.querySelectorAll('[data-add]').forEach(button => button.onclick = () => productEditor(null, button.dataset.add));
  app.querySelectorAll('[data-settings]').forEach(button => button.onclick = () => ingredientSettings(button.dataset.settings));
  app.querySelectorAll('[data-remove-ingredient]').forEach(button => button.onclick = () => removeIngredient(button.dataset.removeIngredient));
  app.querySelectorAll('[data-edit-product]').forEach(button => button.onclick = () => productEditor(button.dataset.editProduct));
  if (focusKey && !modal.open) {
    [...app.querySelectorAll('[data-focus]')].find(el => el.dataset.focus === focusKey)?.focus({preventScroll: true});
    window.scrollTo(0, scrollY);
  }
}

function minimumControl(group) {
  if (!group.fixed) return '<span class="muted">—</span>';
  const target = group.minimum;
  return `<button class="minimum-control ${group.shortage > 0 ? 'stock-low' : ''}" data-settings="${esc(group.name)}" aria-label="Ustaw minimum: ${esc(group.name)}">${target ? `${n(target.amount)} ${esc(target.unit)}` : 'Ustaw minimum'}${group.shortage > 0 ? `<small>Brakuje ${n(group.shortage)} ${esc(target.unit)}</small>` : target ? `<small>Jest ${n(group.on_hand)} ${esc(target.unit)}</small>` : ''}</button>`;
}

async function ingredientSettings(name) {
  while (pending) await queue;
  if (modal.open) return;
  const group = groups().find(group => group.name === name);
  if (!group) return;
  modal.innerHTML = `<div class="dialog-head"><h2 id="stock-title">${esc(name)}</h2><button class="quiet" id="close-stock" aria-label="Zamknij">✕</button></div>
    <form id="settings-form"><label class="field">Kategoria<select name="category">${state.categories.map(category=>`<option ${category===group.category?'selected':''}>${esc(category)}</option>`).join('')}</select></label>
    <label class="fixed-choice"><input type="checkbox" name="fixed" ${group.fixed?'checked':''}> Stały składnik</label>
    <p class="form-hint">Stałe składniki pozostają na liście przy stanie 0. Pozostałe są oznaczone jako „Obiad”.</p>
    <fieldset id="minimum-fields"><legend>Minimalny zapas</legend><div class="fields-row"><label class="field">Ilość<input type="number" name="amount" min="0.01" step="any" value="${group.minimum?.amount ?? ''}" placeholder="Nie ustawiono"></label><label class="field">Jednostka<select name="unit">${['g','ml','szt'].map(unit=>`<option ${unit===group.minimum?.unit?'selected':''}>${unit}</option>`).join('')}</select></label></div></fieldset>
    <p class="form-hint">Np. gramów chleba lub sztuk jaj. Puste pole wyłącza minimum. Przy niedoborze: „Kup” zaznaczone → zakupy online, odznaczone → Twoja lista zakupów.</p>
    <p class="form-error" role="alert"></p><div class="actions"><button type="button" id="cancel-stock">Anuluj</button><button class="primary">Zapisz</button></div></form>`;
  const fixed = modal.querySelector('[name=fixed]');
  fixed.onchange = () => modal.querySelector('#minimum-fields').disabled = !fixed.checked;
  fixed.onchange();
  modal.querySelector('#close-stock').onclick = modal.querySelector('#cancel-stock').onclick = () => { if (!modalSaving) modal.close(); };
  modal.showModal();
  modal.querySelector('[name=amount]').focus();
  modal.querySelector('form').onsubmit = async event => {
    event.preventDefault();
    if (modalSaving) return;
    const form = new FormData(event.target);
    const isFixed = fixed.checked;
    const minimum = isFixed && form.get('amount') !== '' ? {amount:Number(form.get('amount')),unit:form.get('unit')} : null;
    modalSaving = true;
    modal.querySelectorAll('input,select,button').forEach(el => el.disabled = true);
    const ok = await write('settings', {name, category:form.get('category'), fixed:isFixed, minimum});
    modalSaving = false;
    modal.querySelectorAll('input,select,button').forEach(el => el.disabled = false);
    fixed.onchange();
    if (ok) modal.close(); else modal.querySelector('.form-error').textContent = notice.textContent;
  };
}

async function removeIngredient(name) {
  while (pending) await queue;
  if (modal.open) return;
  const group = groups().find(group => group.name === name);
  if (!group) return;
  modal.innerHTML = `<div class="dialog-head"><h2 id="stock-title">Usuń ze spiżarni</h2><button class="quiet" id="close-stock" aria-label="Zamknij">✕</button></div>
    <p>Usunąć <strong>${esc(name)}</strong> ze spiżarni?</p>
    <p>${have(group) ? `Usuniesz też zapisany zapas: <strong>${n(have(group))} opak.</strong>` : 'Składnik zniknie z listy, również przy stanie 0.'}</p>
    <p class="form-hint">Przepisy pozostaną bez zmian. Jeśli wymagają tego składnika, nadal pojawi się on na liście zakupów.</p>
    <p class="form-error" role="alert"></p><div class="actions"><button id="cancel-stock">Anuluj</button><button class="danger" id="confirm-remove">Usuń ze spiżarni</button></div>`;
  modal.querySelector('#close-stock').onclick = modal.querySelector('#cancel-stock').onclick = () => { if (!modalSaving) modal.close(); };
  modal.showModal();
  modal.querySelector('#cancel-stock').focus();
  modal.querySelector('#confirm-remove').onclick = async () => {
    if (modalSaving) return;
    modalSaving = true;
    modal.querySelectorAll('button').forEach(button => button.disabled = true);
    const ok = await write('remove-ingredient', {name});
    modalSaving = false;
    modal.querySelectorAll('button').forEach(button => button.disabled = false);
    if (ok) {
      group.products.forEach(item => drafts.delete('qty-' + item.id));
      drafts.delete('buy-' + name);
      modal.close();
      document.getElementById('pantry-search').focus({preventScroll: true});
      feedback('Usunięto: ' + name);
    }
    else modal.querySelector('.form-error').textContent = notice.textContent;
  };
}

async function productEditor(id = null, ingredient = '') {
  while (pending) await queue;
  if (modal.open) return;
  const item = id ? state.document.items.find(i => i.id === id) : null;
  const linked = item?.bought_against || ingredient;
  modal.innerHTML = `<div class="dialog-head"><h2 id="stock-title">${item ? 'Edytuj produkt' : 'Dodaj zapas'}</h2><button type="button" class="quiet" id="close-stock" aria-label="Zamknij">✕</button></div>
    <form id="stock-form"><label class="field">Składnik<input name="ingredient" list="ingredient-options" required maxlength="200" value="${esc(linked)}"></label>
    <datalist id="ingredient-options">${groups().map(g => `<option value="${esc(g.name)}">`).join('')}</datalist>
    <label class="field">Produkt<input name="name" required maxlength="200" value="${esc(item?.name || ingredient)}" placeholder="Nazwa kupionego produktu"></label>
    <div class="fields-row"><label class="field">Rozmiar opakowania<input name="pack_size" type="number" min="0.01" step="any" inputmode="decimal" required value="${item?.pack_size ?? ''}"></label>
    <label class="field">Jednostka<select name="pack_unit">${['g', 'ml', 'szt'].map(unit => `<option ${item?.pack_unit === unit ? 'selected' : ''}>${unit}</option>`).join('')}</select></label>
    <label class="field">Liczba opakowań<input name="qty" type="number" min="0" step="1" inputmode="numeric" required value="${item?.qty ?? 1}"></label></div>
    <p class="form-hint">Np. 2 opakowania po 450 g. Dla produktów luzem podaj masę całej kupionej porcji i 1 opakowanie.</p>
    <label class="field">Sklep<select name="shop"><option value="">Inny / nie zapisano</option><option value="frisco">Frisco</option><option value="kuchnie_swiata">Kuchnie Świata</option>${item?.shop && !['frisco','kuchnie_swiata'].includes(item.shop)?`<option value="${esc(item.shop)}">${esc(item.shop)}</option>`:''}</select></label>
    <p class="form-error" role="alert"></p><div class="actions"><button type="button" id="cancel-stock">Anuluj</button><button class="primary" id="save-stock">${item ? 'Zapisz zmiany' : 'Dodaj zapas'}</button></div></form>`;
  modal.querySelector('[name=shop]').value = item?.shop || '';
  modal.querySelector('#close-stock').onclick = modal.querySelector('#cancel-stock').onclick = () => { if (!modalSaving) modal.close(); };
  modal.showModal();
  modal.querySelector(item ? '[name=qty]' : ingredient ? '[name=pack_size]' : '[name=ingredient]').focus();
  modal.querySelector('#stock-form').onsubmit = async e => {
    e.preventDefault();
    const f = new FormData(e.target);
    const payload = {name: f.get('name').trim(), bought_against: f.get('ingredient').trim(), pack_size: Number(f.get('pack_size')), pack_unit: f.get('pack_unit'), qty: Number(f.get('qty')), shop: f.get('shop') || null};
    if (id) payload.id = id;
    const button = modal.querySelector('#save-stock');
    if (button.disabled) return;
    modalSaving = true;
    modal.querySelectorAll('input,select,button').forEach(el => el.disabled = true);
    button.textContent = 'Zapisywanie…';
    const ok = await write(id ? 'edit' : 'add', payload);
    modalSaving = false;
    modal.querySelectorAll('input,select,button').forEach(el => el.disabled = false);
    if (ok) modal.close();
    else { modal.querySelector('.form-error').textContent = notice.textContent; button.disabled = false; button.textContent = 'Spróbuj ponownie'; }
  };
}

modal.addEventListener('cancel', e => { if (modalSaving) e.preventDefault(); });
window.addEventListener('beforeunload', e => { if (pending) { e.preventDefault(); e.returnValue = ''; } });
boot();
