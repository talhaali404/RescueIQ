import os
import tempfile

_TEST_DB_DIR = tempfile.mkdtemp(prefix="rescueiq-pytest-")

os.environ["RESCUEIQ_ENV"] = "development"
os.environ["RESCUEIQ_DEMO_MODE"] = "0"
os.environ["SECRET_KEY"] = "test-only-secret-key-never-use-in-production"
os.environ["FLASK_DEBUG"] = "0"
os.environ["RESCUEIQ_ADMIN_EMAIL"] = "test-admin@rescueiq.local"
os.environ["RESCUEIQ_ADMIN_PASSWORD"] = "TestOnly-Admin-Password-123!"
os.environ["RESCUEIQ_DB_PATH"] = os.path.join(_TEST_DB_DIR, "rescueiq.db")
os.environ["RESCUEIQ_BUTTERFLY_DB_PATH"] = os.path.join(_TEST_DB_DIR, "butterfly.db")
os.environ["RESCUEIQ_DRONE_DB_PATH"] = os.path.join(_TEST_DB_DIR, "drone.db")
