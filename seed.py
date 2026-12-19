import pandas as pd
from app import app, slugify
from models import db, Category, Product

def detect_category(name):
    n = str(name).lower()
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
    for key, val in rules:
        if key in n:
            return val
    return 'Прочее'

def detect_brand(name):
    for b in ['Weissgauff', 'Tuvio', 'Haier', 'Whirlpool', 'Schaub Lorenz', 'IKEA', 'GEFEST']:
        if b.lower() in str(name).lower():
            return b
    return None

def run(xlsx_path='data/products.xlsx'):
    df = pd.read_excel(xlsx_path, sheet_name='Лист1')

    df.columns = [str(c).replace('\xa0', ' ').strip() for c in df.columns]
    print('Найденные колонки:', df.columns.tolist())

    rename_map = {}
    for i, c in enumerate(df.columns):
        cl = c.lower()
        if 'наимен' in cl or i == 0:
            rename_map[c] = 'Наименование'
        elif 'кол' in cl or i == 1:
            rename_map[c] = 'кол-во'
        elif 'ррц' in cl or i == 2:
            rename_map[c] = 'РРЦ'
        elif 'продаж' in cl or i == 3:
            rename_map[c] = 'Продажа'
    df = df.rename(columns=rename_map)

    df = df[df['Наименование'].notna() & (df['Наименование'].astype(str).str.strip() != '')].copy()
    df = df[~df['Наименование'].astype(str).str.contains('Итого', case=False, na=False)]

    df['Продажа'] = df['РРЦ'] * 0.85

    with app.app_context():
        # Сначала создаём таблицы, и только потом очищаем старые записи
        db.create_all()
        Product.query.delete()
        Category.query.delete()
        db.session.commit()

        cat_cache = {}
        def get_cat(name):
            if name in cat_cache:
                return cat_cache[name]
            slug = slugify(name)
            c = Category.query.filter_by(slug=slug).first()
            if not c:
                c = Category(name=name, slug=slug)
                db.session.add(c)
                db.session.flush()
            cat_cache[name] = c
            return c

        created = 0
        for _, row in df.iterrows():
            name = str(row['Наименование']).replace('<br>', '').strip()
            if not name:
                continue
            cat = get_cat(detect_category(name))
            qty = int(row['кол-во']) if pd.notna(row['кол-во']) else 0
            price = round(float(row['Продажа']), 2) if pd.notna(row['Продажа']) else 0
            p = Product(
                name=name,
                category_id=cat.id,
                brand=detect_brand(name),
                price=price,
                quantity=qty,
                images=[],
                characteristics={}
            )
            db.session.add(p)
            created += 1
        db.session.commit()
        print(f'Импортировано {created} товаров')

if __name__ == '__main__':
    run()