import os
import shutil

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

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-change-me')
    SQLALCHEMY_DATABASE_URI = 'sqlite:///' + _resolve_db_path()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'img', 'products')
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024
