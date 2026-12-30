            self._sql(statement), () if parameters is None else parameters
        )

    def executemany(self, statement, parameters):
        return self.connection.cursor().executemany(
            self._sql(statement), parameters
        )

    def commit(self):
        self.connection.commit()


DB_INTEGRITY_ERRORS = (sqlite3.IntegrityError,) + (
    (psycopg.IntegrityError,) if psycopg is not None else ()
)

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    ML_AVAILABLE = True
except Exception:
    ML_AVAILABLE = False

app = Flask(__name__)
app.config["RESCUEIQ_USE_POSTGRES"] = USE_POSTGRES

# Vercel is the public production entry point. Cloudflare Worker gateway
# enforcement has been removed so the Vercel domains can serve traffic directly.

from alerts import install_alerts
install_alerts(app)

# Behind nginx/Cloudflare/a load balancer every visitor shares the proxy's IP.
# Set this to the number of proxies in front of the app (never more).
_trusted_proxies = int(os.environ.get("RESCUEIQ_TRUSTED_PROXIES", "0"))
if _trusted_proxies > 0:
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=_trusted_proxies, x_proto=_trusted_proxies)

# Each scrypt hash uses about 32 MB. Unbounded, a signup burst exhausts memory.
_HASH_SLOTS = threading.BoundedSemaphore(
    int(os.environ.get("RESCUEIQ_MAX_PARALLEL_HASHES", "0")) or max(2, os.cpu_count() or 1)
)


def hash_password(password):