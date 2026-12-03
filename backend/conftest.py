import atexit
import os
import shutil
import sys
import tempfile

_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

# Always isolate pytest runs from the developer's local flood_flash.db and .env secret
_TMP_DB_DIR = tempfile.mkdtemp(prefix="flood_flash_pytest_")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-pytest-suite-32bytes")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP_DB_DIR, 'pytest_flood_flash.db')}"
os.environ["_PYTEST_TEMP_DB_ACTIVE"] = "1"


def _cleanup_temp_db():
    try:
        from backend.app.database import engine
        engine.dispose()
    except Exception:
        pass
    shutil.rmtree(_TMP_DB_DIR, ignore_errors=True)


atexit.register(_cleanup_temp_db)
