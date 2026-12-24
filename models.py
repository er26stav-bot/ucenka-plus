from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    slug = db.Column(db.String(120), unique=True, nullable=False)
    products = db.relationship("Product", backref="category", lazy="dynamic")

    def __str__(self):
        return self.name or f"Категория {self.id}"


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(300), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"))
    brand = db.Column(db.String(80))
    price = db.Column(db.Float, nullable=False)
    ozon_price = db.Column(db.Float)
    wb_price = db.Column(db.Float)
    quantity = db.Column(db.Integer, default=1)
    defect_description = db.Column(db.Text)
    description = db.Column(db.Text, default="")
    specs = db.Column(db.JSON)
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
        if best and best > 0 and self.price:
            return round((best - self.price) / best * 100)
        return None

    @property
    def discount_rub(self):
        best = self.best_marketplace_price
        if best and self.price:
            return round(best - self.price)
        return None


class Lead(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"))
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(40), nullable=False)
    comment = db.Column(db.Text)
    status = db.Column(db.String(30), default="new")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    product = db.relationship("Product")


class StockMovement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    type = db.Column(db.String(20), nullable=False)
    qty = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Float, default=0)
    comment = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    product = db.relationship("Product")


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(200), unique=True, nullable=True)
    phone = db.Column(db.String(40), unique=True, nullable=True)
    name = db.Column(db.String(150), default="")
    password_hash = db.Column(db.String(300), nullable=True)
    provider = db.Column(db.String(40), default="local")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_active = db.Column(db.Boolean, default=True)
    avatar = db.Column(db.String(300), default="")
    bonus_balance = db.Column(db.Float, default=0.0)


class OAuthIdentity(db.Model):
    """Связь аккаунта покупателя с внешним провайдером входа (Google и т.п.)."""
    __tablename__ = "oauth_identity"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    provider = db.Column(db.String(40), nullable=False)
    subject = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(200), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User")
    __table_args__ = (db.UniqueConstraint("provider", "subject", name="uq_oauth_provider_subject"),)


class PasswordResetToken(db.Model):
    """Одноразовая ссылка восстановления пароля. В БД хранится только SHA-256 токена."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User")


class ProductView(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    guest_token = db.Column(db.String(80), nullable=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    viewed_at = db.Column(db.DateTime, default=datetime.utcnow)
    product = db.relationship("Product")


class Favorite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    guest_token = db.Column(db.String(80), nullable=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    product = db.relationship("Product")


class CartItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    guest_token = db.Column(db.String(80), nullable=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    qty = db.Column(db.Integer, default=1)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    product = db.relationship("Product")


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    customer_name = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(50), nullable=False)
    comment = db.Column(db.Text, default="")
    delivery_method = db.Column(db.String(50), default="pickup")
    total_amount = db.Column(db.Float, default=0)
    status = db.Column(db.String(30), default="new")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    items = db.relationship("OrderItem", backref="order", cascade="all, delete-orphan")


class OrderItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=True)
    name = db.Column(db.String(300))
    price = db.Column(db.Float, default=0)
    qty = db.Column(db.Integer, default=1)


class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    author_name = db.Column(db.String(150), nullable=False)
    rating = db.Column(db.Integer, nullable=False, default=5)
    text = db.Column(db.Text, default="")
    status = db.Column(db.String(30), default="pending")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    product = db.relationship("Product")


class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    author_name = db.Column(db.String(150), nullable=False)
    text = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, default="")
    status = db.Column(db.String(30), default="pending")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    product = db.relationship("Product")


class NewsPromo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(250), nullable=False)
    text = db.Column(db.Text, default="")
    image_url = db.Column(db.String(500), default="")
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class SearchEvent(db.Model):
    """История поисков и спрос покупателей: текстовые запросы и поиск по фото."""
    id = db.Column(db.Integer, primary_key=True)
    query_text = db.Column(db.Text, default="")
    query_norm = db.Column(db.String(300), default="", index=True)
    mode = db.Column(db.String(16), default="text", index=True)  # text / photo
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    guest_token = db.Column(db.String(80), nullable=True, index=True)
    recognized_title = db.Column(db.String(320), default="")
    brand = db.Column(db.String(120), default="")
    model = db.Column(db.String(120), default="")
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"), nullable=True)
    category_name = db.Column(db.String(160), default="")
    found = db.Column(db.Boolean, default=False, index=True)
    exact_count = db.Column(db.Integer, default=0)
    result_count = db.Column(db.Integer, default=0)
    shown_product_ids = db.Column(db.JSON)
    ocr_text = db.Column(db.Text, default="")
    thumbnail = db.Column(db.LargeBinary, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    user = db.relationship("User")
    category = db.relationship("Category")


class SearchHistory(db.Model):
    """Личная история поиска зарегистрированного пользователя (её можно очистить отдельно от спроса для админки)."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    query_text = db.Column(db.String(300), nullable=False)
    query_norm = db.Column(db.String(300), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    user = db.relationship("User")
