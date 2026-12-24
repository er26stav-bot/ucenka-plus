import os
import shutil
import hashlib

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

def _resolve_db_path():
    default_path = os.path.join(BASE_DIR, 'ucenka.db')
    try:
        with open(default_path, 'ab'):
            pass
        return default_path
    except Exception:
        tmp_path = '/tmp/ucenka.db'
        try:
            if os.path.exists(default_path) and not os.path.exists(tmp_path):
                shutil.copy2(default_path, tmp_path)
        except Exception:
            pass
        return tmp_path


def _database_uri():
    """Layero: PostgreSQL из LAYERO_DATABASE_URL. Локально: SQLite для разработки.

    Файловый диск Layero временный и очищается при каждом перезапуске/сборке,
    поэтому реальные аккаунты, заказы, заявки и спрос нельзя хранить в SQLite
    на продакшене. Платформа сама передаёт строку подключения PostgreSQL.
    """
    raw = (os.environ.get("LAYERO_DATABASE_URL") or os.environ.get("DATABASE_URL") or "").strip()
    if raw:
        if raw.startswith("postgres://"):
            raw = "postgresql+psycopg://" + raw[len("postgres://"):]
        elif raw.startswith("postgresql://"):
            raw = "postgresql+psycopg://" + raw[len("postgresql://"):]
        return raw
    return "sqlite:///" + _resolve_db_path()


def _secret_key():
    explicit = (os.environ.get("SECRET_KEY") or os.environ.get("FLASK_SECRET_KEY") or "").strip()
    if explicit:
        return explicit
    # Если Layero подключена база, её строка содержит секрет. Дополнительно
    # смешиваем пароль администратора: значение не хранится в исходниках.
    material = (os.environ.get("LAYERO_DATABASE_URL") or "") + "|" + (os.environ.get("ADMIN_PASS") or "")
    if material != "|":
        return hashlib.sha256(("ucenka-session|" + material).encode("utf-8")).hexdigest()
    return "dev-secret-change-me"

class Config:
    SECRET_KEY = _secret_key()
    SQLALCHEMY_DATABASE_URI = _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = (
        {"pool_pre_ping": True, "pool_recycle": 180, "pool_size": 2, "max_overflow": 3}
        if SQLALCHEMY_DATABASE_URI.startswith("postgresql") else {}
    )
    DATABASE_BACKEND = "postgresql" if SQLALCHEMY_DATABASE_URI.startswith("postgresql") else "sqlite"
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'img', 'products')
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024
