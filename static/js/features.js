/* Уценка Плюс — новые интерактивные функции: промо-карусель, вкладки товара,
   закреплённое меню, корзина, загрузка аватара, уведомления. */
(function () {
  'use strict';

  function rub(value) {
    // Округление как в Python-формате '%.0f' на сервере (банковское для точных .5),
    // чтобы сумма не менялась на 1 ₽ после пересчёта количества.
    var n = Number(value) || 0, fl = Math.floor(n), frac = n - fl;
    var rounded = Math.abs(frac - 0.5) < 1e-9 ? (fl % 2 === 0 ? fl : fl + 1) : Math.round(n);
    return rounded.toLocaleString('ru-RU') + ' ₽';
  }

  // Небольшое всплывающее уведомление вместо alert().
  window.showSiteToast = function (message, kind) {
    var t = document.getElementById('site-toast');
    if (!t) {
      t = document.createElement('div');
      t.id = 'site-toast';
      t.className = 'site-toast';
      t.setAttribute('role', 'status');
      document.body.appendChild(t);
    }
    t.textContent = message;
    t.classList.remove('err', 'ok', 'show');
    if (kind) t.classList.add(kind);
    void t.offsetWidth;
    t.classList.add('show');
    clearTimeout(t._timer);
    t._timer = setTimeout(function () { t.classList.remove('show'); }, 2600);
  };

  // Верхняя промо-лента главной: автопрокрутка + свайп/скролл + точки.
  var track = document.getElementById('home-banners');
  if (track) {
    var slides = Array.prototype.slice.call(track.querySelectorAll('.home-banner'));
    var dots = document.getElementById('home-banner-dots');
    var index = 0, timer = null, paused = false;
    if (dots) dots.removeAttribute('aria-hidden');
    function updateDots(n) {
      if (!dots) return;
      Array.prototype.forEach.call(dots.children, function (d, i) { d.classList.toggle('active', i === n); d.setAttribute('aria-pressed', i === n ? 'true' : 'false'); });
    }
    function go(n, smooth) {
      if (!slides.length) return;
      index = (n + slides.length) % slides.length;
      track.scrollTo({ left: slides[index].offsetLeft, behavior: smooth === false ? 'auto' : 'smooth' });
      updateDots(index);
    }
    slides.forEach(function (_, i) {
      if (!dots) return;
      var b = document.createElement('button');
      b.type = 'button'; b.setAttribute('aria-label', 'Показать баннер ' + (i + 1)); b.setAttribute('aria-pressed', i === 0 ? 'true' : 'false');
      b.addEventListener('click', function () { go(i); });
      dots.appendChild(b);
    });
    updateDots(0);
    function start() { if (timer || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return; timer = setInterval(function () { if (!paused && !document.hidden) go(index + 1); }, 5200); }
    function pause() { paused = true; }
    function resume() { paused = false; }
    track.addEventListener('pointerenter', pause); track.addEventListener('pointerleave', resume);
    track.addEventListener('focusin', pause); track.addEventListener('focusout', resume);
    track.addEventListener('touchstart', pause, { passive: true }); track.addEventListener('touchend', resume, { passive: true });
    var syncTimer;
    track.addEventListener('scroll', function () {
      clearTimeout(syncTimer); syncTimer = setTimeout(function () {
        var nearest = 0, best = Infinity;
        slides.forEach(function (s, i) { var d = Math.abs(track.scrollLeft - s.offsetLeft); if (d < best) { best = d; nearest = i; } });
        index = nearest; updateDots(index);
      }, 80);
    }, { passive: true });
    start();
  }

  // Горизонтальная прокрутка полосы категорий колесом мыши и перетаскиванием.
  Array.prototype.forEach.call(document.querySelectorAll('.cat-row, .home-banner-viewport'), function (el) {
    el.addEventListener('wheel', function (e) {
      if (Math.abs(e.deltaY) > Math.abs(e.deltaX) && el.scrollWidth > el.clientWidth) { el.scrollLeft += e.deltaY; e.preventDefault(); }
    }, { passive: false });
    var down = false, startX = 0, startLeft = 0, moved = false;
    el.addEventListener('pointerdown', function (e) {
      if (e.pointerType !== 'mouse' || e.button !== 0) return;
      down = true; moved = false; startX = e.clientX; startLeft = el.scrollLeft;
    });
    el.addEventListener('pointermove', function (e) {
      if (!down) return;
      var dx = e.clientX - startX;
      if (Math.abs(dx) > 4) { moved = true; el.classList.add('dragging'); el.scrollLeft = startLeft - dx; }
    });
    function stopDrag() { down = false; el.classList.remove('dragging'); }
    el.addEventListener('pointerup', stopDrag); el.addEventListener('pointerleave', stopDrag); el.addEventListener('pointercancel', stopDrag);
    el.addEventListener('click', function (e) { if (moved) { e.preventDefault(); moved = false; } }, true);
  });

  // Вкладки в карточке товара.
  Array.prototype.forEach.call(document.querySelectorAll('[data-product-tabs]'), function (box) {
    var buttons = Array.prototype.slice.call(box.querySelectorAll('[data-tab-target]'));
    function activate(btn) {
      buttons.forEach(function (b) { var on = b === btn; b.classList.toggle('active', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
      Array.prototype.forEach.call(box.querySelectorAll('.product-tab-panel'), function (p) { var on = p.id === btn.getAttribute('data-tab-target'); p.classList.toggle('active', on); p.hidden = !on; });
    }
    buttons.forEach(function (b, i) {
      b.addEventListener('click', function () { activate(b); });
      b.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
          e.preventDefault();
          var next = buttons[(i + (e.key === 'ArrowRight' ? 1 : -1) + buttons.length) % buttons.length];
          next.focus(); activate(next);
        }
      });
    });
  });

  // Загрузка фото профиля: проверяем размер, показываем превью и отправляем форму.
  window.previewThenSubmitAvatar = function (input) {
    if (!input.files || !input.files[0]) return;
    var file = input.files[0];
    if (file.size > 8 * 1024 * 1024) { alert('Фото больше 8 МБ. Выберите файл поменьше.'); input.value = ''; return; }
    if (!/^image\//.test(file.type || '')) { alert('Выберите изображение JPG, PNG или WEBP.'); input.value = ''; return; }
    var reader = new FileReader();
    reader.onload = function (ev) {
      var img = document.getElementById('profile-avatar-img'), fb = document.getElementById('profile-avatar-fallback');
      if (!img) { img = document.createElement('img'); img.id = 'profile-avatar-img'; img.className = 'profile-avatar-img'; img.alt = 'Фото профиля'; img.src = ev.target.result; if (fb) fb.replaceWith(img); else document.getElementById('profile-avatar-wrap').appendChild(img); }
      else img.src = ev.target.result;
      var okay = true; if (!okay) return;
      setTimeout(function () { input.form.submit(); }, 120);
    };
    reader.readAsDataURL(file);
  };

  // Единое обновление чисел корзины в интерфейсе.
  window.updateCartUI = function (d) {
    if (!d || d.ok === false) return;
    if (d.total !== undefined) document.querySelectorAll('[data-cart-total]').forEach(function (el) { el.textContent = rub(d.total); });
    if (d.total !== undefined) document.querySelectorAll('[data-cart-total-inline]').forEach(function (el) { el.textContent = rub(d.total); });
    if (d.old_total !== undefined) document.querySelectorAll('[data-cart-old]').forEach(function (el) { el.textContent = rub(d.old_total); });
    if (d.savings !== undefined) document.querySelectorAll('[data-cart-savings]').forEach(function (el) { el.textContent = '−' + rub(d.savings); });
    if (d.count !== undefined) {
      document.querySelectorAll('[data-cart-count]').forEach(function (el) { el.textContent = d.count; el.classList.toggle('is-empty', !Number(d.count)); });
      document.querySelectorAll('a[href="/cart"] .badge').forEach(function (el) { el.textContent = d.count; });
      document.querySelectorAll('[data-cart-count-label]').forEach(function (el) { el.textContent = d.count + ' шт.'; });
      document.querySelectorAll('[data-cart-count-top]').forEach(function (el) { el.textContent = d.count; });
    }
  };

  // Количество в корзине: −, + или ручной ввод.
  window.changeCartQty = async function (itemId, delta, input) {
    var card = document.querySelector('.cart-item-card[data-id="' + itemId + '"]');
    if (!card) return;
    var inp = input || card.querySelector('.cart-qty-stepper input');
    var old = parseInt(card.dataset.qty || inp.value, 10) || 1;
    var qty = Number(delta) ? Math.max(1, Math.min(99, old + Number(delta))) : Math.max(1, Math.min(99, parseInt(inp.value, 10) || old));
    inp.value = qty;
    if (qty === old) return;
    var buttons = card.querySelectorAll('button');
    buttons.forEach(function (b) { b.disabled = true; });
    card.classList.add('loading');
    try {
      var r = await fetch('/api/cart/update', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ item_id: itemId, qty: qty }) });
      var d = await r.json();
      if (d.ok) {
        updateCartUI(d);
        var price = parseFloat(card.dataset.price || '0') || 0;
        var oldPrice = parseFloat(card.dataset.oldPrice || card.dataset.price || '0') || price;
        card.querySelectorAll('[data-item-subtotal]').forEach(function (el) { el.textContent = rub(price * qty); });
        var s = card.querySelector('.cart-item-mobile-price s'); if (s && oldPrice > price) s.textContent = rub(oldPrice * qty);
        card.dataset.qty = qty; inp.value = qty;
      } else { inp.value = old; showSiteToast('Не удалось изменить количество', 'err'); }
    } catch (e) { inp.value = old; showSiteToast('Ошибка соединения. Попробуйте ещё раз.', 'err'); }
    buttons.forEach(function (b) { b.disabled = false; });
    card.classList.remove('loading');
  };

  window.openCheckout = function (itemId) {
    var modal = document.getElementById('checkout-modal');
    if (!modal) return;
    var title = document.getElementById('checkout-modal-title');
    var subtitle = document.getElementById('checkout-modal-summary');
    var hidden = document.getElementById('checkout-item-id');
    var submit = modal.querySelector('.cart-checkout-submit');
    var file = document.getElementById('cart-checkout-result');
    if (file) { file.textContent = ''; file.className = 'form-result'; }
    if (itemId) {
      var card = document.querySelector('.cart-item-card[data-id="' + itemId + '"]');
      if (!card) return;
      var qty = parseInt(card.querySelector('.cart-qty-stepper input').value, 10) || 1;
      var price = parseFloat(card.dataset.price || '0') || 0;
      var name = card.querySelector('.cart-item-title h3') ? card.querySelector('.cart-item-title h3').textContent : 'товар';
      hidden.value = itemId; title.textContent = 'Быстрое оформление';
      subtitle.textContent = name + ' · ' + qty + ' шт. · ' + rub(price * qty);
      if (submit) submit.textContent = 'Купить сейчас';
    } else {
      hidden.value = ''; title.textContent = 'Оформление заказа';
      var totalEl = document.querySelector('.cart-summary [data-cart-total]');
      var totalText = totalEl ? totalEl.textContent : '';
      var countText = document.querySelector('.cart-heading-count') ? document.querySelector('.cart-heading-count').textContent : '';
      subtitle.textContent = 'В заказе: ' + countText + (totalText ? ' · ' + totalText : '') + '. Проверьте состав и оставьте контакты.';
      if (submit) submit.textContent = 'Отправить заказ';
    }
    modal.classList.add('open'); modal.setAttribute('aria-hidden', 'false'); document.body.classList.add('checkout-open');
    setTimeout(function () { var n = document.getElementById('chk-name'); if (n && !n.value) n.focus(); }, 100);
  };

  window.closeCheckout = function () {
    var modal = document.getElementById('checkout-modal'); if (!modal) return;
    modal.classList.remove('open'); modal.setAttribute('aria-hidden', 'true'); document.body.classList.remove('checkout-open');
  };

  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeCheckout(); });
  var checkoutForm = document.getElementById('cart-checkout-form');
  if (checkoutForm) checkoutForm.addEventListener('submit', async function (e) {
    e.preventDefault();
    var btn = checkoutForm.querySelector('.cart-checkout-submit');
    var out = document.getElementById('cart-checkout-result');
    var hidden = document.getElementById('checkout-item-id');
    btn.disabled = true; btn.textContent = 'Отправляем…';
    try {
      var res = await fetch('/api/order', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
        name: document.getElementById('chk-name').value.trim(), phone: document.getElementById('chk-phone').value.trim(),
        comment: document.getElementById('chk-comment').value.trim(), delivery: document.getElementById('chk-delivery').value,
        item_id: hidden.value ? parseInt(hidden.value, 10) : null
      }) });
      var data = await res.json();
      if (data.ok) {
        out.textContent = '✅ Заказ №' + data.order_id + ' принят! Менеджер скоро свяжется с вами.'; out.className = 'form-result ok';
        btn.textContent = 'Заказ принят';
        setTimeout(function () { location.href = '/account'; }, 1600);
      } else { out.textContent = '❌ ' + (data.error || 'Не удалось оформить заказ'); out.className = 'form-result err'; btn.disabled = false; btn.textContent = hidden.value ? 'Купить сейчас' : 'Отправить заказ'; }
    } catch (err) { out.textContent = '❌ Ошибка соединения. Попробуйте ещё раз.'; out.className = 'form-result err'; btn.disabled = false; btn.textContent = hidden.value ? 'Купить сейчас' : 'Отправить заказ'; }
  });
})();
