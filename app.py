import os
import os, re, json, urllib.request, urllib.parse
from datetime import datetime, timedelta
import requests
from flask import Flask, render_template, request, jsonify, Response
from config import Config
from models import db, Category, Product, Lead, StockMovement
from flask_admin import Admin
from flask_admin.contrib.sqla import ModelView
from flask_admin.theme import Bootstrap4Theme

app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)

# AUTO_CREATE_TABLES
try:
    with app.app_context():
        db.create_all()
except Exception as _e:
    print("DB create_all error:", _e)



def get_db_path():
    uri = app.config.get('SQLALCHEMY_DATABASE_URI', '')
    if uri.startswith('sqlite:///'):
        return uri[len('sqlite:///'):]
    return os.path.join(os.path.dirname(__file__), 'ucenka.db')

def guess_category(p):
    try:
        if p.category and p.category.name and p.category.name != 'Прочее':
            return p.category.name
    except Exception:
        pass
    n = (p.name or '').lower()
    rules = [
        ('посудомоеч', 'Посудомоечные машины'),
        ('вытяжк', 'Вытяжки'),
        ('стиральн', 'Стиральные машины'),
        ('сушильн', 'Сушильные машины'),
        ('холодильник', 'Холодильники'),
        ('морозильн', 'Морозильные лари'),
        ('полотенцесушител', 'Полотенцесушители'),
        ('раковин', 'Раковины'),
        ('смесител', 'Смесители'),
        ('духовой шкаф', 'Духовые шкафы'),
        ('газовая панел', 'Газовые панели'),
    ]
    for k, v in rules:
        if k in n:
            return v
    return 'Прочее'


def norm_search(s):
    s = str(s or '').lower().replace('ё', 'е').replace('\u00a0', ' ')
    s = re.sub(r'[^0-9a-zа-я]+', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s

def search_matches(query, *fields):
    q = norm_search(query)
    if not q:
        return True
    hay = ' '.join(norm_search(f) for f in fields if f)
    tokens = [t for t in q.split() if t]
    if tokens and all(t in hay for t in tokens):
        return True
    return q.replace(' ', '') in hay.replace(' ', '')

def slugify(text):
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text, flags=re.UNICODE)
    text = re.sub(r'[-\s]+', '-', text)
    return text

@app.context_processor
def inject_contacts():
    return {
        'ADDRESS': 'г. Ставрополь, ул. 50 лет ВЛКСМ, 16/6, цокольный этаж',
        'PHONE': '+7 934 010-77-70',
        'PHONE_RAW': '+79340107770',
        'HOURS': 'Ежедневно 10:00–20:00',
        'STORE': 'Уценка Плюс',
    }

@app.route('/')
def index():
    categories = Category.query.order_by(Category.name).all()
    with_discount = [p for p in Product.query.all() if p.discount_percent and p.discount_percent > 0]
    with_discount.sort(key=lambda p: p.discount_percent, reverse=True)
    return render_template('index.html', categories=categories, top_deals=with_discount[:8])

@app.route('/catalog')
def catalog():
    q = request.args.get('q', '').strip()
    cat = request.args.get('category', '')
    brand = request.args.get('brand', '')
    price_min = request.args.get('price_min', type=float)
    price_max = request.args.get('price_max', type=float)
    sort = request.args.get('sort', 'new')

    query = Product.query
    if cat: query = query.join(Category).filter(Category.slug == cat)
    if brand: query = query.filter(Product.brand == brand)
    if price_min is not None: query = query.filter(Product.price >= price_min)
    if price_max is not None: query = query.filter(Product.price <= price_max)

    products = query.all()

    if q:
        filtered = []
        for p in products:
            cat_name = p.category.name if p.category else ''
            if search_matches(q, p.name, p.brand, cat_name):
                filtered.append(p)
        products = filtered

    if sort == 'price_asc': products.sort(key=lambda p: p.price)
    elif sort == 'price_desc': products.sort(key=lambda p: -p.price)
    elif sort == 'discount': products.sort(key=lambda p: p.discount_percent or 0, reverse=True)
    else: products.sort(key=lambda p: p.id, reverse=True)

    categories = Category.query.order_by(Category.name).all()
    brands = sorted({b[0] for b in db.session.query(Product.brand).distinct().all() if b[0]})

    return render_template('catalog.html', products=products, categories=categories, brands=brands,
        filters={'q': q, 'category': cat, 'brand': brand, 'price_min': price_min or '', 'price_max': price_max or '', 'sort': sort})

@app.route('/product/<int:pid>')
def product(pid):
    p = Product.query.get_or_404(pid)
    similar = Product.query.filter(Product.category_id == p.category_id, Product.id != p.id).limit(4).all()
    return render_template('product.html', product=p, similar=similar)


@app.route('/warranty')
def warranty_page():
    return render_template('warranty.html')

@app.route('/contacts')
def contacts():
    return render_template('contacts.html')

def send_telegram(text, reply_markup=None):
    token = os.environ.get('TELEGRAM_TOKEN', '').strip()
    chat_id = os.environ.get('TELEGRAM_CHAT_ID', '').strip()
    if not token or not chat_id:
        return {'ok': False, 'error': 'not configured'}
    try:
        url = f'https://api.telegram.org/bot{token}/sendMessage'
        payload = {'chat_id': chat_id, 'text': text, 'parse_mode': 'HTML'}
        if reply_markup:
            payload['reply_markup'] = reply_markup
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=6) as resp:
            return {'ok': resp.status == 200, 'status': resp.status}
    except Exception as e:
        return {'ok': False, 'error': str(e)}

def send_ntfy(text):
    topic = os.environ.get('NTFY_TOPIC', '').strip() or 'ucenka_plus_stavropol_9340107770'
    try:
        url = f'https://ntfy.sh/{topic}'
        clean = text.replace('<b>', '').replace('</b>', '')
        data = clean.encode('utf-8')
        req = urllib.request.Request(
            url,
            data=data,
            method='POST',
            headers={
                'Content-Type': 'text/plain; charset=utf-8',
                'Title': 'New Order - Ucenka Plus',
                'Priority': 'high',
                'Tags': 'bell',
            }
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            return {'ok': resp.status == 200, 'status': resp.status, 'topic': topic}
    except Exception as e:
        return {'ok': False, 'error': str(e), 'topic': topic}

def normalize_phone_digits(phone):
    d = re.sub(r"\D", "", str(phone or ""))
    if d.startswith("8") and len(d) == 11:
        d = "7" + d[1:]
    if len(d) == 10:
        d = "7" + d
    return d

def build_lead_html(lead, prod=None):
    digits = normalize_phone_digits(lead.phone)
    wa_text = urllib.parse.quote(f"Здравствуйте, {lead.name}! Это магазин Уценка Плюс по поводу вашей заявки на сайте.")
    lines = [
        '<b>НОВАЯ ЗАЯВКА С САЙТА «Уценка Плюс»</b>',
        f'Имя: <b>{lead.name}</b>',
        f'Телефон: <a href="tel:+{digits}">+{digits}</a>',
    ]
    if prod:
        lines.append(f'Товар: <b>{prod.name}</b> — {int(prod.price)} руб.')
    if lead.comment:
        lines.append(f'Комментарий: {lead.comment}')
    lines.append(f'<a href="https://wa.me/{digits}?text={wa_text}">💬 Написать в WhatsApp</a>')
    markup = {
        "inline_keyboard": [[
            {"text": "💬 WhatsApp", "url": f"https://wa.me/{digits}?text={wa_text}"}
        ]]
    }
    return "\n".join(lines), markup

def build_lead_text(lead, prod=None):
    lines = [
        'НОВАЯ ЗАЯВКА С САЙТА «Уценка Плюс»',
        f'Имя: {lead.name}',
        f'Телефон: {lead.phone}',
    ]
    if prod:
        lines.append(f'Товар: {prod.name} — {int(prod.price)} руб.')
    if lead.comment:
        lines.append(f'Комментарий: {lead.comment}')
    return '\n'.join(lines)

@app.route('/api/lead', methods=['POST'])
def api_lead():
    data = request.get_json(silent=True) or {}
    name = (data.get('name') or '').strip()
    phone = (data.get('phone') or '').strip()
    if not name or not phone:
        return jsonify({'ok': False, 'error': 'Укажите имя и телефон'}), 400
    lead = Lead(product_id=data.get('product_id'), name=name, phone=phone, comment=(data.get('comment') or '').strip())
    db.session.add(lead)
    db.session.commit()

    prod = db.session.get(Product, lead.product_id) if lead.product_id else None
    text_plain = build_lead_text(lead, prod)
    text_html, markup = build_lead_html(lead, prod)

    tg_res = send_telegram(text_html, reply_markup=markup)
    nt_res = send_ntfy(text_plain)

    print('\n' + text_plain + '\n', flush=True)
    try:
        with open('leads_log.txt', 'a', encoding='utf-8') as f:
            f.write(text_plain + '\n---\n')
    except Exception as e:
        print('log error:', e)

    return jsonify({'ok': True, 'telegram': tg_res, 'ntfy': nt_res})

@app.route('/test-notify')
def test_notify():
    nt = send_ntfy('Тестовое уведомление с сайта Уценка Плюс')
    tg = send_telegram('<b>Тестовое уведомление</b> с сайта Уценка Плюс')
    return jsonify({'ntfy': nt, 'telegram': tg})

def check_admin():
    auth = request.authorization
    return bool(auth and auth.username == 'admin' and auth.password == os.environ.get('ADMIN_PASS', 'change-me'))

@app.route('/api/leads-list')
def api_leads_list():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})
    leads = Lead.query.order_by(Lead.id.desc()).limit(50).all()
    out = []
    for l in leads:
        prod = db.session.get(Product, l.product_id) if l.product_id else None
        out.append({
            'id': l.id,
            'created_at': l.created_at.strftime('%d.%m.%Y %H:%M:%S') if l.created_at else '',
            'name': l.name,
            'phone': l.phone,
            'comment': l.comment or '',
            'product': prod.name if prod else '',
            'price': prod.price if prod else 0,
            'status': l.status or 'new',
            'digits': normalize_phone_digits(l.phone),
        })
    return jsonify(out)

@app.route('/api/lead-status', methods=['POST'])
def api_lead_status():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})
    data = request.get_json(silent=True) or {}
    lead = db.session.get(Lead, int(data.get('id', 0)))
    if not lead:
        return jsonify({'ok': False})
    lead.status = 'done' if data.get('status') == 'done' else 'new'
    db.session.commit()
    return jsonify({'ok': True, 'status': lead.status})

@app.route('/leads-panel')
def leads_panel():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})
    html = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Заявки — Уценка Плюс</title>
<style>
body{font-family:system-ui,sans-serif;background:#f4f5f7;margin:0;padding:12px;color:#111}
.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}
.btn{background:#ff6b00;color:#fff;border:none;padding:8px 14px;border-radius:8px;font-weight:600;cursor:pointer}
.card{background:#fff;border-radius:10px;padding:12px;margin-bottom:10px;border-left:5px solid #ff6b00;box-shadow:0 2px 6px rgba(0,0,0,.06)}
.phone{font-size:1.15rem;font-weight:800}
.meta{font-size:.85rem;color:#555;margin-top:4px}
</style></head><body>
<div class="top">
  <h2 style="margin:0">Заявки с сайта</h2>
  <button class="btn" id="soundBtn">Включить звук</button>
</div>
<div id="list">Загрузка...</div>
<script>
let soundOn = false;
let lastMaxId = 0;
let audioCtx = null;
document.getElementById('soundBtn').onclick = () => {
  soundOn = !soundOn;
  if (soundOn) {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    document.getElementById('soundBtn').textContent = 'Звук включён';
  } else {
    document.getElementById('soundBtn').textContent = 'Включить звук';
  }
};
function beep() {
  if (!soundOn || !audioCtx) return;
  const o = audioCtx.createOscillator();
  const g = audioCtx.createGain();
  o.type = 'sine'; o.frequency.value = 880;
  o.connect(g); g.connect(audioCtx.destination);
  o.start(); setTimeout(() => o.stop(), 250);
}
async function markDone(id) {
  await fetch('/api/lead-status', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({id, status: 'done'})
  });
  load();
}
async function load() {
  const r = await fetch('/api/leads-list');
  const data = await r.json();
  if (data.length && data[0].id > lastMaxId) {
    if (lastMaxId > 0) beep();
    lastMaxId = data[0].id;
  }
  const box = document.getElementById('list');
  if (!data.length) { box.innerHTML = '<p>Заявок пока нет</p>'; return; }
  const wa = (d) => `https://wa.me/${d}?text=${encodeURIComponent('Здравствуйте! Это магазин «Уценка Плюс» по поводу вашей заявки на сайте.')}`;
  box.innerHTML = data.map(x => `
    <div class="card" style="${x.status === 'done' ? 'opacity:.65;border-left-color:#16a34a' : ''}">
      <div class="phone">${x.phone}</div>
      <div><b>${x.name}</b> ${x.status === 'done' ? '✅' : ''}</div>
      <div class="meta">${x.created_at}</div>
      <div class="meta">Товар: ${x.product || '-'} ${x.price ? '(' + Math.round(x.price) + ' руб.)' : ''}</div>
      ${x.comment ? `<div class="meta">Комментарий: ${x.comment}</div>` : ''}
      <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">
        <a class="btn" style="text-decoration:none" href="tel:+${x.digits}">📞 Позвонить</a>
        <a class="btn" style="text-decoration:none;background:#25D366" target="_blank" href="${wa(x.digits)}">💬 WhatsApp</a>
        ${x.status !== 'done' ? `<button class="btn" style="background:#16a34a" onclick="markDone(${x.id})">✅ Обработан</button>` : ''}
      </div>
    </div>`).join('');
}
load();
setInterval(load, 7000);
</script></body></html>"""
    return html


def send_telegram_document(file_path, caption='Бэкап базы Уценка Плюс'):
    token = os.environ.get('TELEGRAM_TOKEN', '').strip()
    chat_id = os.environ.get('TELEGRAM_CHAT_ID', '').strip()
    if not token or not chat_id:
        return {'ok': False, 'error': 'not configured'}
    try:
        url = f'https://api.telegram.org/bot{token}/sendDocument'
        with open(file_path, 'rb') as f:
            files = {'document': (os.path.basename(file_path), f)}
            data = {'chat_id': chat_id, 'caption': caption}
            resp = requests.post(url, data=data, files=files, timeout=25)
        return {'ok': resp.status_code == 200, 'status': resp.status_code}
    except Exception as e:
        return {'ok': False, 'error': str(e)}

@app.route('/stock')
def stock_page():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})
    html = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<title>Склад — Уценка Плюс</title>
<style>
*{box-sizing:border-box}
body{font-family:system-ui,sans-serif;background:#f4f5f7;margin:0;padding:10px 10px 90px;color:#111}
.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:8px;flex-wrap:wrap}
.top h1{font-size:1.2rem;margin:0}
.btn{background:#ff6b00;color:#fff;border:none;padding:10px 14px;border-radius:10px;font-weight:700;cursor:pointer;font-size:0.95rem;text-decoration:none;display:inline-block;text-align:center}
.btn-gray{background:#e5e7eb;color:#111}
.btn-green{background:#16a34a}
.btn-red{background:#dc2626}
.btn-blue{background:#2563eb}
.search{width:100%;padding:12px;font-size:1rem;border:1px solid #d1d5db;border-radius:10px;margin-bottom:10px}
.card{background:#fff;border-radius:12px;padding:12px;margin-bottom:10px;box-shadow:0 2px 6px rgba(0,0,0,.06);border-left:5px solid #ff6b00}
.card h3{margin:0 0 6px;font-size:0.98rem;line-height:1.25}
.meta{font-size:0.82rem;color:#555;margin-bottom:4px}
.qty{font-size:1.1rem;font-weight:800;color:#111}
.actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.actions .btn{padding:8px 10px;font-size:0.86rem;flex:1;min-width:90px}
.summary{background:#fff7ed;border-radius:12px;padding:10px 12px;margin-bottom:10px;font-size:0.9rem;line-height:1.5}
.toast{position:fixed;bottom:16px;left:12px;right:12px;background:#111;color:#fff;padding:12px 16px;border-radius:10px;text-align:center;display:none;z-index:9999;font-weight:600}
.modal{position:fixed;inset:0;background:rgba(0,0,0,.55);display:none;align-items:center;justify-content:center;padding:12px;z-index:10000}
.modal-box{background:#fff;border-radius:14px;padding:16px;width:100%;max-width:420px}
.modal-box h3{margin:0 0 10px}
.modal-box input,.modal-box textarea{width:100%;padding:10px;margin-bottom:8px;border:1px solid #d1d5db;border-radius:8px;font-size:1rem}
</style></head><body>
<div class="top">
  <h1>📦 Склад</h1>
  <div style="display:flex;gap:6px;flex-wrap:wrap">
    <a class="btn btn-gray" href="/stock/history">Журнал</a>
    <button class="btn btn-blue" onclick="backupTg()">📤 В Telegram</button>
    <a class="btn btn-gray" href="/stock/backup-db">📥 Скачать</a>
  </div>
</div>
<div class="summary" id="summary">Загрузка сводки...</div>
<input class="search" id="q" placeholder="Поиск по названию или модели..." oninput="debounceSearch()">
<div id="list">Загрузка...</div>

<div class="modal" id="op-modal" onclick="if(event.target===this)closeOp()">
  <div class="modal-box">
    <h3 id="op-title">Операция</h3>
    <div id="op-product" style="font-size:0.9rem;margin-bottom:10px;color:#444"></div>
    <input type="number" id="op-qty" value="1" min="1">
    <input type="number" id="op-amount" placeholder="Сумма (₽) — необязательно" step="0.01">
    <input type="text" id="op-comment" placeholder="Комментарий (необязательно)">
    <div style="display:flex;gap:8px;margin-top:6px">
      <button class="btn btn-green" style="flex:1" onclick="submitOp()">Подтвердить</button>
      <button class="btn btn-gray" style="flex:1" onclick="closeOp()">Отмена</button>
    </div>
  </div>
</div>
<div class="toast" id="toast"></div>

<script>
let currentOp = null;
let currentProduct = null;
let productsMap = {};

function toast(msg) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.style.display = 'block';
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => { t.style.display = 'none'; }, 2500);
}

function debounceSearch() {
  clearTimeout(window._searchTimer);
  window._searchTimer = setTimeout(loadList, 250);
}

async function loadSummary() {
  try {
    const r = await fetch('/api/stock/summary');
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const d = await r.json();
    document.getElementById('summary').innerHTML =
      `Сегодня продаж: <b>${d.today_qty} шт</b> на <b>${Math.round(d.today_sum)} ₽</b><br>` +
      `7 дней: <b>${d.week_qty} шт</b> на <b>${Math.round(d.week_sum)} ₽</b> · ` +
      `30 дней: <b>${d.month_qty} шт</b> на <b>${Math.round(d.month_sum)} ₽</b>` +
      (d.error ? `<br><span style="color:#dc2626">Ошибка: ${d.error}</span>` : '');
  } catch (e) {
    document.getElementById('summary').innerHTML = '<span style="color:#dc2626">Ошибка сводки: ' + e.message + '</span>';
  }
}

async function loadList() {
  try {
    const q = document.getElementById('q').value.trim();
    const r = await fetch('/api/stock/search?q=' + encodeURIComponent(q));
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const items = await r.json();
    productsMap = {};
    items.forEach(p => { productsMap[p.id] = p; });
    const box = document.getElementById('list');
    if (!items.length) { box.innerHTML = '<p style="color:#666">Ничего не найдено</p>'; return; }
    box.innerHTML = items.map(p => `
      <div class="card">
        <div class="meta">${p.category || ''}</div>
        <h3>${p.name}</h3>
        <div class="meta">Цена: <b>${Math.round(p.price)} ₽</b> · Остаток: <span class="qty">${p.quantity} шт.</span></div>
        <div class="actions">
          <button class="btn btn-red" onclick="openOp('sale', ${p.id})">−1 Продажа</button>
          <button class="btn btn-green" onclick="openOp('in', ${p.id})">+ Приход</button>
          <button class="btn btn-gray" onclick="openOp('adjust', ${p.id})">Корректировка</button>
        </div>
      </div>`).join('');
  } catch (e) {
    document.getElementById('list').innerHTML = '<p style="color:#dc2626">Ошибка загрузки: ' + e.message + '</p>';
  }
}

function openOp(type, id) {
  const p = productsMap[id];
  if (!p) return;
  currentOp = type;
  currentProduct = id;
  const name = p.name;
  const price = p.price;
  const titles = {sale: 'Продажа', 'in': 'Приход товара', adjust: 'Корректировка остатка'};
  document.getElementById('op-title').textContent = titles[type] || 'Операция';
  document.getElementById('op-product').textContent = name;
  document.getElementById('op-qty').value = 1;
  document.getElementById('op-amount').value = type === 'sale' && price ? Math.round(price) : '';
  document.getElementById('op-amount').placeholder = type === 'sale' ? 'Сумма продажи (₽)' : 'Сумма закупки (₽) — необязательно';
  document.getElementById('op-comment').value = '';
  document.getElementById('op-modal').style.display = 'flex';
}

function closeOp() {
  document.getElementById('op-modal').style.display = 'none';
  currentOp = null;
}

async function submitOp() {
  if (!currentOp || !currentProduct) { alert('Не выбрана операция или товар'); return; }
  const qty = parseInt(document.getElementById('op-qty').value, 10) || 1;
  const amount = parseFloat(document.getElementById('op-amount').value) || 0;
  const comment = document.getElementById('op-comment').value.trim();
  try {
    const r = await fetch('/api/stock/action', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({product_id: currentProduct, action: currentOp, qty: qty, amount: amount, comment: comment})
    });
    const text = await r.text();
    let d = {};
    try { d = JSON.parse(text); } catch (e) { d = {ok: false, error: text || ('HTTP ' + r.status)}; }
    if (d.ok) {
      toast('✅ Выполнено. Остаток: ' + d.quantity + ' шт.');
      closeOp();
      loadList();
      loadSummary();
    } else {
      alert('Ошибка: ' + (d.error || 'не удалось'));
    }
  } catch (e) { alert('Ошибка соединения: ' + e.message); }
}

async function backupTg() {
  toast('Отправляем базу в Telegram...');
  const r = await fetch('/api/backup-telegram', {method:'POST'});
  const d = await r.json();
  if (d.ok) toast('📤 База отправлена в Telegram');
  else toast('❌ Ошибка: ' + (d.error || 'не настроено'));
}

loadSummary();
loadList();
</script></body></html>"""
    return html

@app.route('/stock/history')
def stock_history_page():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})
    html = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Журнал склада — Уценка Плюс</title>
<style>
body{font-family:system-ui,sans-serif;background:#f4f5f7;margin:0;padding:10px;color:#111}
.top{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}
.btn{background:#ff6b00;color:#fff;border:none;padding:8px 12px;border-radius:8px;font-weight:600;text-decoration:none;display:inline-block}
.item{background:#fff;border-radius:10px;padding:10px;margin-bottom:8px;font-size:0.88rem;border-left:4px solid #2563eb}
.item.sale{border-left-color:#dc2626}
.item.in{border-left-color:#16a34a}
.item.adjust{border-left-color:#6b7280}
.meta{color:#555;font-size:0.8rem;margin-top:4px}
</style></head><body>
<div class="top"><h2 style="margin:0">Журнал операций</h2><a class="btn" href="/stock">← Назад на склад</a></div>
<div id="list">Загрузка...</div>
<script>
async function load() {
  const r = await fetch('/api/stock/history');
  const data = await r.json();
  const box = document.getElementById('list');
  if (!data.length) { box.innerHTML = '<p>Операций пока нет</p>'; return; }
  const labels = {sale: 'Продажа', 'in': 'Приход', adjust: 'Корректировка'};
  box.innerHTML = data.map(x => `
    <div class="item ${x.type}">
      <div><b>${labels[x.type] || x.type}</b>: ${x.name}</div>
      <div>Кол-во: <b>${x.qty} шт.</b> ${x.amount ? '· Сумма: <b>' + Math.round(x.amount) + ' ₽</b>' : ''}</div>
      ${x.comment ? `<div class="meta">Комментарий: ${x.comment}</div>` : ''}
      <div class="meta">${x.created_at}</div>
    </div>`).join('');
}
load();
</script></body></html>"""
    return html

@app.route('/api/stock/search')
def api_stock_search():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})

    try:
        db.create_all()
    except Exception:
        pass
    q = (request.args.get('q') or '').strip().lower().replace('ё', 'е')
    products = Product.query.order_by(Product.name).all()
    if q:
        products = [p for p in products if q in (p.name or '').lower().replace('ё', 'е')]
    out = []
    for p in products[:60]:
        out.append({
            'id': p.id, 'name': p.name, 'price': p.price,
            'quantity': p.quantity or 0,
            'category': guess_category(p)
        })
    return jsonify(out)

@app.route('/api/stock/action', methods=['POST'])
def api_stock_action():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})

    try:
        db.create_all()
    except Exception:
        pass
    data = request.get_json(silent=True) or {}
    p = db.session.get(Product, int(data.get('product_id', 0)))
    if not p:
        return jsonify({'ok': False, 'error': 'Товар не найден'}), 404
    action = data.get('action')
    qty = int(data.get('qty') or 1)
    amount = float(data.get('amount') or 0)
    comment = (data.get('comment') or '').strip()

    if action == 'sale':
        if (p.quantity or 0) < qty:
            return jsonify({'ok': False, 'error': f'Недостаточно остатка (есть {p.quantity} шт.)'})
        p.quantity = (p.quantity or 0) - qty
        if not amount:
            amount = round((p.price or 0) * qty, 2)
        mv = StockMovement(product_id=p.id, type='sale', qty=qty, amount=amount, comment=comment)
        msg = f"💰 ПРОДАЖА: {p.name} — {qty} шт. на {int(amount)} руб. Остаток: {p.quantity} шт."
    elif action == 'in':
        p.quantity = (p.quantity or 0) + qty
        mv = StockMovement(product_id=p.id, type='in', qty=qty, amount=amount, comment=comment)
        msg = f"📦 ПРИХОД: {p.name} — +{qty} шт. Остаток: {p.quantity} шт."
    elif action == 'adjust':
        old = p.quantity or 0
        p.quantity = qty
        diff = p.quantity - old
        mv = StockMovement(product_id=p.id, type='adjust', qty=diff, amount=0, comment=comment or f'Было {old}, стало {p.quantity}')
        msg = f"📋 КОРРЕКТИРОВКА: {p.name} — было {old}, стало {p.quantity} шт."
    else:
        return jsonify({'ok': False, 'error': 'Неизвестное действие'})

    db.session.add(mv)
    db.session.commit()

    send_telegram(f"<b>{msg}</b>")
    send_ntfy(msg)
    return jsonify({'ok': True, 'quantity': p.quantity})

@app.route('/api/stock/history')
def api_stock_history():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})

    try:
        db.create_all()
    except Exception:
        pass
    mvs = StockMovement.query.order_by(StockMovement.id.desc()).limit(200).all()
    out = []
    for m in mvs:
        out.append({
            'id': m.id,
            'type': m.type,
            'name': m.product.name if m.product else '',
            'qty': m.qty,
            'amount': m.amount or 0,
            'comment': m.comment or '',
            'created_at': m.created_at.strftime('%d.%m.%Y %H:%M:%S') if m.created_at else ''
        })
    return jsonify(out)

@app.route('/api/stock/summary')
def api_stock_summary():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})
    try:
        try:
            db.create_all()
        except Exception:
            pass
        now = datetime.utcnow()
        def calc(delta_days):
            start = now - timedelta(days=delta_days)
            rows = StockMovement.query.filter(
                StockMovement.type == 'sale',
                StockMovement.created_at >= start
            ).all()
            return sum(abs(r.qty or 0) for r in rows), sum((r.amount or 0) for r in rows)
        t_qty, t_sum = calc(1)
        w_qty, w_sum = calc(7)
        m_qty, m_sum = calc(30)
        return jsonify({
            'today_qty': t_qty, 'today_sum': t_sum,
            'week_qty': w_qty, 'week_sum': w_sum,
            'month_qty': m_qty, 'month_sum': m_sum
        })
    except Exception as e:
        return jsonify({
            'today_qty': 0, 'today_sum': 0,
            'week_qty': 0, 'week_sum': 0,
            'month_qty': 0, 'month_sum': 0,
            'error': str(e)
        })

@app.route('/api/backup-telegram', methods=['POST'])
def api_backup_telegram():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})
    db_path = get_db_path()
    if not os.path.exists(db_path):
        return jsonify({'ok': False, 'error': 'ucenka.db не найден'})
    res = send_telegram_document(db_path, caption=f'Бэкап базы Уценка Плюс ({datetime.now().strftime("%d.%m.%Y %H:%M")})')
    return jsonify(res)

@app.route('/stock/backup-db')
def stock_backup_db():
    if not check_admin():
        return Response('Auth required', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})
    db_path = get_db_path()
    if not os.path.exists(db_path):
        return 'ucenka.db не найден', 404
    with open(db_path, 'rb') as f:
        content = f.read()
    return Response(content, mimetype='application/octet-stream', headers={
        'Content-Disposition': 'attachment; filename=ucenka.db'
    })

class ProtectedModelView(ModelView):
    def is_accessible(self):
        return check_admin()
    def inaccessible_callback(self, name, **kwargs):
        return ('<h1>Требуется авторизация</h1>', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})

admin = Admin(app, name='Уценка Плюс — админка', theme=Bootstrap4Theme())
admin.add_view(ProtectedModelView(Category, db.session))
admin.add_view(ProtectedModelView(Product, db.session))
admin.add_view(ProtectedModelView(Lead, db.session))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=False, host='0.0.0.0', port=port)