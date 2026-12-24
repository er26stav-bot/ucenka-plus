/* Уценка Плюс — живой поиск с 2 букв, подсказки «товары и бренды»,
   история поиска, популярные запросы, автообновление карточек. */
(function () {
  'use strict';
  var POLL_KEY = 1201;
  var areas = Array.prototype.slice.call(document.querySelectorAll('.js-search-area'));
  if (!areas.length) return;
  var inputs = Array.prototype.slice.call(document.querySelectorAll('.js-live-search-input'));
  var pageType = document.body.dataset.page || 'other';
  var isHome = pageType === 'home';
  var isSearchPage = pageType === 'search';
  var HISTORY_KEY = 'ucenka_search_history_v1';
  var currentQuery = '';
  var reqCounter = 0;
  var fetchTimer = null;
  var recordTimer = null;
  var lastTriggerArea = areas[0];
  var boot = window.SEARCH_BOOT || {serverHistory: [], popular: [], initialQuery: ''};

  function norm(s) {
    return String(s || '').toLowerCase().replace(/ё/g, 'е').replace(/[^0-9a-zа-я]+/g, ' ').trim();
  }
  function getLocalHistory() {
    try { var v = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]'); return Array.isArray(v) ? v.filter(function (x) { return typeof x === 'string' && x.trim(); }) : []; }
    catch (e) { return []; }
  }
  function saveLocalHistory(q) {
    q = String(q || '').trim(); if (norm(q).length < 2) return;
    var list = getLocalHistory().filter(function (x) { return norm(x) !== norm(q); });
    list.unshift(q); list = list.slice(0, 10);
    try { localStorage.setItem(HISTORY_KEY, JSON.stringify(list)); } catch (e) {}
    renderHistory();
  }
  function combinedHistory() {
    var out = [], seen = {};
    getLocalHistory().concat(Array.isArray(boot.serverHistory) ? boot.serverHistory : []).forEach(function (q) {
      var k = norm(q); if (k.length < 2 || seen[k]) return; seen[k] = 1; out.push(String(q).trim());
    });
    return out.slice(0, 10);
  }
  function renderHistory() {
    var box = document.getElementById('search-history-chips'); if (!box) return;
    var list = combinedHistory();
    box.replaceChildren();
    list.forEach(function (q) {
      var b = document.createElement('button'); b.type = 'button'; b.className = 'search-history-chip'; b.dataset.searchFill = q; b.textContent = q; box.appendChild(b);
    });
    var empty = document.getElementById('search-history-empty'); if (empty) empty.hidden = list.length > 0;
    var clear = document.getElementById('clear-search-history'); if (clear) clear.hidden = list.length === 0;
  }
  function syncInputs(q, source) {
    inputs.forEach(function (inp) { if (inp !== source && inp.value !== q) inp.value = q; });
  }
  function hideSuggestions(area) {
    if (!area) { areas.forEach(function (a) { var p = a.querySelector('.js-search-suggestions'); if (p) p.hidden = true; }); return; }
    var p = area.querySelector('.js-search-suggestions'); if (p) p.hidden = true;
  }
  function hideAllSuggestions() { hideSuggestions(null); }

  function renderSuggestions(area, suggestions) {
    var panel = area.querySelector('.js-search-suggestions'); if (!panel) return;
    panel.replaceChildren();
    suggestions = Array.isArray(suggestions) ? suggestions : [];
    if (!suggestions.length) { panel.hidden = true; return; }
    var brands = suggestions.filter(function (s) { return s.type === 'brand'; });
    var products = suggestions.filter(function (s) { return s.type === 'product'; });
    function addTitle(text) { var d = document.createElement('div'); d.className = 'search-suggestion-title'; d.textContent = text; panel.appendChild(d); }
    if (brands.length) {
      addTitle('Бренды');
      brands.forEach(function (s) {
        var b = document.createElement('button'); b.type = 'button'; b.className = 'search-suggestion search-suggestion-brand';
        var tag = document.createElement('span'); tag.className = 'search-suggestion-type'; tag.textContent = 'Бренд';
        var label = document.createElement('span'); label.className = 'search-suggestion-label'; label.textContent = s.label;
        var arrow = document.createElement('span'); arrow.className = 'search-suggestion-arrow'; arrow.textContent = '→';
        b.append(tag, label, arrow);
        b.addEventListener('click', function (e) {
          e.preventDefault(); var val = s.value || s.label; syncInputs(val, null);
          panel.hidden = true; onQueryInput(val, area, true);
        });
        panel.appendChild(b);
      });
    }
    if (products.length) {
      addTitle('Товары');
      products.forEach(function (s) {
        var a = document.createElement('a'); a.className = 'search-suggestion search-suggestion-product'; a.href = '/product/' + s.product_id;
        var tag = document.createElement('span'); tag.className = 'search-suggestion-type'; tag.textContent = 'Товар';
        var label = document.createElement('span'); label.className = 'search-suggestion-label'; label.textContent = s.label;
        var arrow = document.createElement('span'); arrow.className = 'search-suggestion-arrow'; arrow.textContent = '→';
        a.append(tag, label, arrow); panel.appendChild(a);
      });
    }
    panel.hidden = !(brands.length || products.length);
  }

  function showHomeResults(data) {
    var box = document.getElementById('home-live-results'); if (!box) return;
    var oldProducts = document.getElementById('home-products-section');
    box.replaceChildren();
    var top = document.createElement('div'); top.className = 'search-live-topline home-live-topline';
    var status = document.createElement('span'); status.textContent = data.total ? ('По запросу «' + data.query + '» найдено товаров: ' + data.total) : ('По запросу «' + data.query + '» ничего не найдено');
    top.appendChild(status);
    if (data.total > data.shown) {
      var all = document.createElement('a'); all.href = data.catalog_url; all.textContent = 'Показать все результаты (' + data.total + ') →'; top.appendChild(all);
    }
    var content = document.createElement('div'); content.innerHTML = data.html || '';
    box.append(top, content); box.hidden = false;
    if (oldProducts) oldProducts.hidden = true;
    document.body.classList.add('home-searching');
  }
  function clearHomeResults() {
    var box = document.getElementById('home-live-results'); var oldProducts = document.getElementById('home-products-section');
    if (box) { box.hidden = true; box.replaceChildren(); }
    if (oldProducts) oldProducts.hidden = false;
    document.body.classList.remove('home-searching');
  }
  function showSearchPageResults(data) {
    var empty = document.getElementById('search-empty-state'); var live = document.getElementById('search-live-state');
    var status = document.getElementById('search-live-status'); var box = document.getElementById('search-live-results'); var all = document.getElementById('search-all-link');
    if (!empty || !live || !box) return;
    if (empty) empty.hidden = true; live.hidden = false;
    status.textContent = data.total ? ('Найдено товаров: ' + data.total + (data.total > data.shown ? ' · показаны первые ' + data.shown : '')) : 'По вашему запросу ничего не найдено';
    box.innerHTML = data.html || '';
    if (all) { all.hidden = !(data.total > data.shown); all.href = data.catalog_url || '/catalog?q=' + encodeURIComponent(data.query); all.textContent = 'Показать все результаты (' + data.total + ') →'; }
  }
  function clearSearchPageResults() {
    var empty = document.getElementById('search-empty-state'); var live = document.getElementById('search-live-state');
    if (empty) empty.hidden = false; if (live) live.hidden = true;
    if (isSearchPage) renderHistory();
  }
  function scheduleRecord(q) {
    clearTimeout(recordTimer);
    recordTimer = setTimeout(function () {
      if (norm(q).length < 2) return;
      saveLocalHistory(q);
      fetch('/api/search/record', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ q: q }) }).catch(function () {});
      if (isSearchPage) { if (!Array.isArray(boot.serverHistory)) boot.serverHistory = []; if (document.body.dataset.authenticated === '1') boot.serverHistory.unshift(q); }
    }, 1250);
  }
  async function runSearch(q, area) {
    q = String(q || '').trim(); currentQuery = q; lastTriggerArea = area || lastTriggerArea;
    if (norm(q).length < 2) {
      hideAllSuggestions(); if (isHome) clearHomeResults(); if (isSearchPage) clearSearchPageResults();
      return;
    }
    var myReq = ++reqCounter;
    try {
      var r = await fetch('/api/search/live?q=' + encodeURIComponent(q), { headers: { 'Accept': 'application/json' } });
      var data = await r.json();
      if (myReq !== reqCounter || currentQuery !== q) return;
      renderSuggestions(lastTriggerArea, data.suggestions);
      if (isHome) showHomeResults(data);
      if (isSearchPage) showSearchPageResults(data);
      scheduleRecord(q);
    } catch (e) {
      // Сеть недоступна: остаётся обычная отправка формы Enter.
      if (isSearchPage && !document.getElementById('search-live-state').hidden) {
        var st = document.getElementById('search-live-status'); if (st) st.textContent = 'Не удалось загрузить результаты. Проверьте соединение и попробуйте ещё раз.';
      }
    }
  }
  function onQueryInput(q, area, immediate) {
    q = String(q || '').trim(); currentQuery = q; lastTriggerArea = area || areas[0];
    syncInputs(q, null); clearTimeout(fetchTimer); clearTimeout(recordTimer);
    if (norm(q).length < 2) {
      hideAllSuggestions(); if (isHome) clearHomeResults(); if (isSearchPage) clearSearchPageResults();
      if (isSearchPage) { reqCounter++; }
      return;
    }
    if (isSearchPage) { var empty = document.getElementById('search-empty-state'); if (empty) empty.hidden = true; var live = document.getElementById('search-live-state'); if (live) live.hidden = false; }
    if (immediate) { runSearch(q, lastTriggerArea); return; }
    fetchTimer = setTimeout(function () { runSearch(q, lastTriggerArea); }, isHome || isSearchPage ? 230 : 520);
  }

  inputs.forEach(function (inp) {
    var area = inp.closest('.js-search-area');
    inp.addEventListener('input', function () {
      var q = inp.value.trim();
      if (isHome || isSearchPage) onQueryInput(q, area, false);
      else if (norm(q).length >= 2) {
        clearTimeout(fetchTimer); fetchTimer = setTimeout(function () { window.location.href = '/search?q=' + encodeURIComponent(inp.value.trim()); }, 420);
      }
    });
    inp.addEventListener('focus', function () {
      lastTriggerArea = area;
      if (norm(inp.value).length >= 2) runSearch(inp.value.trim(), area);
    });
    inp.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { hideAllSuggestions(); inp.blur(); }
    });
  });
  Array.prototype.forEach.call(document.querySelectorAll('.js-search-form'), function (form) {
    form.addEventListener('submit', function (e) {
      var inp = form.querySelector('.js-live-search-input'); if (!inp) return;
      var q = inp.value.trim(); if (norm(q).length < 2) { e.preventDefault(); return; }
      e.preventDefault(); lastTriggerArea = inp.closest('.js-search-area');
      if (isHome || isSearchPage) { onQueryInput(q, lastTriggerArea, true); hideSuggestions(null); }
      else window.location.href = '/search?q=' + encodeURIComponent(q);
    });
  });
  document.addEventListener('click', function (e) {
    var fill = e.target.closest ? e.target.closest('[data-search-fill]') : null;
    if (fill) {
      var q = fill.getAttribute('data-search-fill') || fill.textContent.trim();
      var area = isSearchPage ? (document.querySelector('.js-search-area[data-search-role="page"]') || lastTriggerArea) : lastTriggerArea;
      syncInputs(q, null);
      var pageInput = document.getElementById('search-page-input'); if (pageInput && isSearchPage) pageInput.focus();
      onQueryInput(q, area, true); return;
    }
    if (!e.target.closest || !e.target.closest('.js-search-area')) hideAllSuggestions();
  });
  var clearBtn = document.getElementById('clear-search-history');
  if (clearBtn) clearBtn.addEventListener('click', async function () {
    try { localStorage.removeItem(HISTORY_KEY); } catch (e) {}
    boot.serverHistory = [];
    try { await fetch('/api/search/history/clear', { method: 'POST', headers: { 'Content-Type': 'application/json' } }); } catch (e) {}
    renderHistory();
  });
  renderHistory();
  var initial = (new URLSearchParams(window.location.search).get('q') || boot.initialQuery || '').trim();
  if (initial) syncInputs(initial, null);
  if (initial && (isHome || isSearchPage)) {
    var preferred = isSearchPage ? (document.querySelector('.js-search-area[data-search-role="page"]') || areas[0]) : areas[0];
    setTimeout(function () { onQueryInput(initial, preferred, true); }, 30);
  }
  // Показываем понятный индикатор на время локального OCR/CLIP-распознавания фото.
  window.siteSubmitPhotoSearch = function (input) {
    if (!input || !input.files || !input.files[0]) return;
    var ov = document.getElementById('photo-processing-overlay');
    if (!ov) {
      ov = document.createElement('div'); ov.id = 'photo-processing-overlay'; ov.className = 'photo-processing-overlay'; ov.setAttribute('role', 'status'); ov.setAttribute('aria-live', 'polite');
      var sp = document.createElement('div'); sp.className = 'photo-processing-spinner'; sp.setAttribute('aria-hidden', 'true');
      var st = document.createElement('strong'); st.textContent = 'Ищем товар по фотографии…';
      var sm = document.createElement('small'); sm.textContent = 'Распознаём название и модель, сравниваем форму и цвет с каталогом. Это может занять несколько секунд.';
      ov.append(sp, st, sm); document.body.appendChild(ov);
    }
    ov.classList.add('show');
    setTimeout(function () { input.form.submit(); }, 60);
  };
  window.addEventListener('pageshow', function () { var ov = document.getElementById('photo-processing-overlay'); if (ov) ov.classList.remove('show'); });
})();
