"""Supabase Postgres and private Storage for the hosted instance."""
import json
import logging
import os
import secrets
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

log = logging.getLogger(__name__)
BUCKET = "erti-media"
SUPABASE_CA = Path(__file__).resolve().parent / "certs" / "supabase-prod-ca-2021.crt"


class HostedUnavailable(RuntimeError):
    pass


class Storage:
    def __init__(self, base, key):
        root = urlsplit(base)
        if root.scheme != "https" or not root.hostname or root.path not in ("", "/") or root.query or root.fragment or root.username:
            raise ValueError("ERTI_SUPABASE_URL musi wskazywać adres HTTPS projektu.")
        self.base = base.rstrip("/") + "/storage/v1"
        self.key = key

    def request(self, method, path, body=None, headers=None, missing_ok=False):
        authorization = {"apikey": self.key}
        if not self.key.startswith("sb_secret_"):
            authorization["Authorization"] = "Bearer " + self.key
        request = Request(self.base + path, data=body, method=method, headers=authorization | (headers or {}))
        try:
            with urlopen(request, timeout=30) as response:
                return response.status, dict(response.headers.items()), response.read()
        except HTTPError as error:
            if missing_ok and error.code in (400, 404):
                payload = error.read(2048)
                if error.code == 404 or b"Bucket not found" in payload:
                    return 404, {}, b""
            if error.code == 416 and headers and "Range" in headers:
                return 416, dict(error.headers.items()), b""
            raise HostedUnavailable(f"Supabase Storage HTTP {error.code}") from None
        except (OSError, URLError):
            raise HostedUnavailable("Supabase Storage jest niedostępny.") from None

    def ensure_bucket(self):
        path = f"/bucket/{BUCKET}"
        status, _, body = self.request("GET", path, missing_ok=True)
        if status == 404:
            payload = json.dumps({"id": BUCKET, "name": BUCKET, "public": False}).encode()
            self.request("POST", "/bucket", payload, {"Content-Type": "application/json"})
        elif json.loads(body).get("public") is not False:
            raise HostedUnavailable(f"Zasobnik {BUCKET} musi być prywatny.")

    def upload(self, key, content, mime):
        self.request("POST", f"/object/{BUCKET}/{key}", content, {"Content-Type": mime})

    def download(self, key, byte_range=None):
        headers = {"Range": byte_range} if byte_range else None
        return self.request("GET", f"/object/authenticated/{BUCKET}/{key}", headers=headers)

    def remove(self, key):
        payload = json.dumps({"prefixes": [key]}).encode()
        self.request("DELETE", f"/object/{BUCKET}", payload, {"Content-Type": "application/json"})


class HostedDatabase:
    def __init__(self, dsn, storage, options=None):
        self.dsn = dsn
        self.storage = storage
        self.options = options or {
            "sslmode": "verify-full",
            "sslrootcert": os.environ.get("ERTI_DB_CA") or str(SUPABASE_CA),
            "gssencmode": "disable",  # Require TLS even if libpq has GSS credentials.
        }

    @classmethod
    def from_env(cls):
        dsn = os.environ.get("ERTI_DATABASE_URL")
        if not dsn:
            return None
        base = os.environ.get("ERTI_SUPABASE_URL")
        key = os.environ.get("ERTI_SUPABASE_SECRET_KEY")
        if not base or not key or key.startswith("sb_publishable_"):
            raise ValueError("Ustaw ERTI_SUPABASE_URL i serwerowy ERTI_SUPABASE_SECRET_KEY.")
        return cls(dsn, Storage(base, key))

    def connect(self):
        import psycopg
        from psycopg.rows import dict_row

        try:
            conn = psycopg.connect(self.dsn, connect_timeout=7, row_factory=dict_row, **self.options)
            try:
                conn.execute("SET search_path TO erti, pg_catalog")
                conn.commit()
            except Exception:
                conn.close()
                raise
        except psycopg.OperationalError as error:
            detail = str(error).lower()
            categories = (
                ("password authentication failed", "password authentication failed"),
                ("tenant or user not found", "pooler tenant or user not found"),
                ("certificate verify failed", "TLS certificate verification failed"),
                ("certificate", "TLS certificate error"),
                ("could not translate host name", "DNS resolution failed"),
                ("timeout", "connection timeout"),
                ("connection refused", "connection refused"),
                ("network is unreachable", "network unreachable"),
                ("too many connections", "connection limit reached"),
                ("invalid connection", "invalid connection configuration"),
            )
            reason = next((label for marker, label in categories if marker in detail), "unclassified operational error")
            log.error("Supabase Postgres connection failed: %s", reason)
            raise HostedUnavailable("Baza Supabase jest niedostępna: " + reason) from None
        return HostedConnection(conn, self.storage)

    def initialize(self):
        sql = Path(__file__).with_name("supabase.sql").read_text()
        with closing(self.connect()) as db, db:
            db.begin_write()
            db.execute(sql)
            self.storage.ensure_bucket()


class HostedConnection:
    hosted = True

    def __init__(self, connection, storage):
        self.connection = connection
        self.storage = storage
        self.staged = []

    def execute(self, query, values=()):
        # Only internal SQL templates reach this adapter.
        return self.connection.execute(query.replace("?", "%s"), values) if values else self.connection.execute(query)

    def executemany(self, query, values):
        with self.connection.cursor() as cursor:
            cursor.executemany(query.replace("?", "%s"), values)

    def begin_write(self):
        self.execute("SELECT pg_advisory_xact_lock(711329115)")

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, kind, value, trace):
        if kind is not None:
            self.rollback()
            for key in self.staged:
                try:
                    self.storage.remove(key)
                except HostedUnavailable:
                    log.warning("Nie udało się usunąć niedokończonego pliku.")
        else:
            # Leave uploaded files intact if a network failure makes the outcome of COMMIT unknown.
            self.connection.commit()
            self.cleanup()
        self.staged.clear()

    def upload(self, data, mime):
        key = secrets.token_hex(24)
        self.staged.append(key)
        self.storage.upload(key, data, mime)
        return key

    def retire(self, key):
        if key:
            self.execute("INSERT INTO media_cleanup VALUES (?) ON CONFLICT DO NOTHING", (key,))

    def cleanup(self):
        try:
            for row in self.execute("SELECT storage_key FROM media_cleanup LIMIT 8").fetchall():
                key = row["storage_key"]
                self.storage.remove(key)
                self.execute("DELETE FROM media_cleanup WHERE storage_key=?", (key,))
            self.connection.commit()
        except Exception:
            self.rollback()
            log.warning("Usuwanie poprzednich plików zostanie ponowione po następnym zapisie.")
