import os, re, json, urllib.request
from flask import Flask, render_template, request, jsonify, Response
from config import Config
from models import db, Category, Product, Lead
from flask_admin import Admin
from flask_admin.contrib.sqla import ModelView
from flask_admin.theme import Bootstrap4Theme

app = Flask(__name__)
app.config.from_object(Config)
db.init_app(app)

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
        ql = q.lower().replace('ё', 'е')
        filtered = []
        for p in products:
            hay = (p.name or '').lower().replace('ё', 'е')
            brand_hay = (p.brand or '').lower().replace('ё', 'е')
            cat_hay = (p.category.name or '').lower().replace('ё', 'е') if p.category else ''
            if ql in hay or ql in brand_hay or ql in cat_hay:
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
