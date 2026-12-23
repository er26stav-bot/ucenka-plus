
function openBuyModal(id, name) {
  const m = document.getElementById('buy-modal');
  if (!m) return;
  document.getElementById('buy-product-id').value = id;
  document.getElementById('buy-product-name').textContent = name || '';
  m.classList.add('open');
}
function closeBuyModal() { document.getElementById('buy-modal')?.classList.remove('open'); }

async function addToCart(pid) {
  const r = await fetch('/api/cart/add', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({product_id: pid, qty: 1})});
  const d = await r.json();
  if (d.ok) alert('Товар добавлен в корзину! Товаров в корзине: ' + d.cart_count);
}
async function toggleFav(pid, btn) {
  const r = await fetch('/api/fav/toggle', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({product_id: pid})});
  const d = await r.json();
  if (d.ok) {
    if (btn) btn.innerHTML = d.in_fav ? '💖 В избранном' : '❤️ В избранное';
    const badge = document.querySelector('a[href="/favorites"] .badge');
    if (badge) badge.textContent = d.count;
  }
}
async function updateCartItem(itemId, qty) {
  const r = await fetch('/api/cart/update', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({item_id: itemId, qty: parseInt(qty)})});
  const d = await r.json();
  if (d.ok) {
    const el = document.getElementById('cart-total-val');
    if (el) el.textContent = Math.round(d.total) + ' ₽';
  }
}
async function removeCartItem(itemId) {
  const r = await fetch('/api/cart/remove', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({item_id: itemId})});
  const d = await r.json();
  if (d.ok) location.reload();
}
document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('buy-form');
  if (form) form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData(form);
    const res = await fetch('/api/lead', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({product_id: parseInt(fd.get('product_id')) || null, name: fd.get('name'), phone: fd.get('phone'), comment: fd.get('comment')})
    });
    const data = await res.json();
    const result = document.getElementById('buy-result');
    if (data.ok) { result.textContent = '✅ Спасибо! Менеджер свяжется с вами.'; result.className = 'form-result ok'; setTimeout(closeBuyModal, 2500); }
    else { result.textContent = '❌ ' + (data.error || 'Ошибка'); result.className = 'form-result err'; }
  });
  const chk = document.getElementById('checkout-form');
  if (chk) chk.addEventListener('submit', async (e) => {
    e.preventDefault();
    const res = await fetch('/api/order', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name:document.getElementById('chk-name').value, phone:document.getElementById('chk-phone').value, comment:document.getElementById('chk-comment').value, delivery:document.getElementById('chk-delivery').value})});
    const data = await res.json();
    if (data.ok) { alert('Заявка отправлена!'); location.href='/'; }
    else alert('Ошибка: ' + (data.error || ''));
  });
});


// === FIX: главное меню и фильтры прячутся вниз и всплывают при прокрутке вверх ===
(function(){
  var header = document.getElementById('site-header');
  if (!header) return;
  // В карточке товара шапка обычная: она не закрепляется и не всплывает,
  // чтобы не перекрывать фото, цену и кнопки при просмотре товара.
  if (document.body.classList.contains('page-product')) return;
  var filters = document.querySelector('.filters');
  var lastY = window.scrollY || 0;
  var ticking = false;

  function syncHeaderHeight(){
    document.documentElement.style.setProperty('--header-h', header.offsetHeight + 'px');
  }
  function setRevealed(revealed){
    if (header) header.classList.toggle('hide', !revealed);
    if (filters) filters.classList.toggle('hide', !revealed);
  }
  function onScroll(){
    var y = window.scrollY || 0;
    var delta = y - lastY;
    if (y <= 80) setRevealed(true);
    else if (delta > 4) setRevealed(false);
    else if (delta < -4) setRevealed(true);
    lastY = y;
    syncHeaderHeight();
    ticking = false;
  }
  function requestScroll(){
    if (!ticking) { window.requestAnimationFrame(onScroll); ticking = true; }
  }

  syncHeaderHeight();
  setRevealed(true);
  window.addEventListener('scroll', requestScroll, {passive: true});
  window.addEventListener('resize', function(){ syncHeaderHeight(); requestScroll(); }, {passive: true});
  window.addEventListener('load', syncHeaderHeight);
  if (window.ResizeObserver && header) new ResizeObserver(syncHeaderHeight).observe(header);
})();

// === FIX: toggleFav с SVG-сердечком ===
async function toggleFav(pid, btn) {
  const r = await fetch('/api/fav/toggle', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({product_id: pid})});
  const d = await r.json();
  if (d.ok) {
    if (btn) {
      btn.classList.toggle('active', d.in_fav);
      const svg = btn.querySelector('.heart-icon');
      if (svg) svg.classList.toggle('active', d.in_fav);
      const txt = btn.querySelector('.fav-text');
      if (txt) txt.textContent = d.in_fav ? 'В избранном' : 'В избранное';
    }
    const badge = document.querySelector('a[href="/favorites"] .badge');
    if (badge) badge.textContent = d.count;
  }
}
