from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    slug = db.Column(db.String(120), unique=True, nullable=False)
    products = db.relationship('Product', backref='category', lazy='dynamic')

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(300), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'))
    brand = db.Column(db.String(80))
    price = db.Column(db.Float, nullable=False)
    ozon_price = db.Column(db.Float)
    wb_price = db.Column(db.Float)
    quantity = db.Column(db.Integer, default=1)
    defect_description = db.Column(db.Text)
    characteristics = db.Column(db.JSON)
    images = db.Column(db.JSON)
    source_url = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def best_marketplace_price(self):
        vals = [v for v in (self.ozon_price, self.wb_price) if v]
        return min(vals) if vals else None

    @property
    def discount_percent(self):
        best = self.best_marketplace_price
        if best and best > 0:
            return round((best - self.price) / best * 100)
        return None

    @property
    def discount_rub(self):
        best = self.best_marketplace_price
        return round(best - self.price) if best else None

class Lead(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'))
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(40), nullable=False)
    comment = db.Column(db.Text)
    status = db.Column(db.String(30), default='new')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    product = db.relationship('Product')


class StockMovement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    type = db.Column(db.String(20), nullable=False)  # sale, in, adjust
    qty = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Float, default=0)
    comment = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    product = db.relationship('Product')
