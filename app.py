import os, re, json, urllib.request
from flask import Flask, render_template, request, jsonify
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

    # Поиск по русским буквам без учёта регистра через Python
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

def send_ntfy(text):
    topic = os.environ.get('NTFY_TOPIC', '').strip() or 'ucenka_plus_stavropol_9340107770'
    if not topic:
        return False
    try:
        url = f'https://ntfy.sh/{topic}'
        data = text.replace('<b>', '').replace('</b>', '').encode('utf-8')
        print(f'[ntfy] Отправка в канал {topic}...')
        req = urllib.request.Request(url, data=data)
        with urllib.request.urlopen(req, timeout=10) as resp:
            print(f'[ntfy] Ответ: {resp.status}')
            return resp.status == 200
    except Exception as e:
        print('Ошибка отправки в ntfy:', e)
        return False

def beep_pc():
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        pass

def send_telegram(text):
    token = os.environ.get('TELEGRAM_TOKEN', '').strip()
    chat_id = os.environ.get('TELEGRAM_CHAT_ID', '').strip()
    if not token or not chat_id:
        return False
    try:
        url = f'https://api.telegram.org/bot{token}/sendMessage'
        data = json.dumps({'chat_id': chat_id, 'text': text, 'parse_mode': 'HTML'}).encode('utf-8')
        req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except Exception as e:
        print('Ошибка отправки в Telegram:', e)
        return False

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

    # Формируем текст заявки
    prod = Product.query.get(lead.product_id) if lead.product_id else None
    lines = [
        '🛒 <b>НОВАЯ ЗАЯВКА С САЙТА «Уценка Плюс»</b>',
        f'Имя: {lead.name}',
        f'Телефон: {lead.phone}',
    ]
    if prod:
        lines.append(f'Товар: {prod.name} — {int(prod.price)} ₽')
    if lead.comment:
        lines.append(f'Комментарий: {lead.comment}')
    text = '\n'.join(lines)
    print('\n' + text + '\n')

    # Дублируем в файл leads_log.txt
    try:
        with open('leads_log.txt', 'a', encoding='utf-8') as f:
            f.write(text.replace('<b>', '').replace('</b>', '') + '\n---\n')
    except Exception as e:
        print('Не удалось записать leads_log.txt:', e)

    # Отправляем в Telegram, если настроено
    send_telegram(text)
    return jsonify({'ok': True})

class ProtectedModelView(ModelView):
    def is_accessible(self):
        auth = request.authorization
        return auth and auth.username == 'admin' and auth.password == os.environ.get('ADMIN_PASS', 'change-me')
    def inaccessible_callback(self, name, **kwargs):
        return ('<h1>Требуется авторизация</h1>', 401, {'WWW-Authenticate': 'Basic realm="Admin"'})

admin = Admin(app, name='Уценка Плюс — админка', theme=Bootstrap4Theme())
admin.add_view(ProtectedModelView(Category, db.session))
admin.add_view(ProtectedModelView(Product, db.session))
admin.add_view(ProtectedModelView(Lead, db.session))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True, host='0.0.0.0', port=5000)
