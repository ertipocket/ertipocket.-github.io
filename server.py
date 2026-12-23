"""Erti Pocket Studio and token-scoped participant PWA."""

import argparse
import hmac
import json
import math
import os
import re
import secrets
import shutil
import tempfile
import time
from collections import deque
from contextlib import closing
from email.parser import BytesParser
from email.policy import default
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlsplit

import studio_views as views
from atlas import REGIONS
from backup import MAX_BYTES, make_backup, restore_backup
from geocoder import lookup
from hosted_store import HostedDatabase, HostedUnavailable
from studio_store import (
    BASE, MIME, TAGS, UPLOAD_LIMIT, authorized_media, connect, content_bytes,
    file_format, guide_for, initialize, media_name_limit, new_day, new_trip,
)

PUBLIC = {
    "styles.css": ("styles.css", "text/css"),
    "studio.js": ("studio.js", "text/javascript"),
    "leaflet.js": ("vendor/leaflet.js", "text/javascript"),
    "leaflet.css": ("vendor/leaflet.css", "text/css"),
    "icon-192.png": ("assets/icon-192.png", "image/png"),
}
PWA = {
    "": ("index.html", "text/html"),
    "styles.css": PUBLIC["styles.css"],
    "app.js": ("app.js", "text/javascript"),
    "sw.js": ("sw.js", "text/javascript"),
    "manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "assets/icon-192.png": PUBLIC["icon-192.png"],
    "assets/icon-512.png": ("assets/icon-512.png", "image/png"),
    "assets/hero.webp": ("assets/hero.webp", "image/webp"),
    "vendor/leaflet.js": ("vendor/leaflet.js", "text/javascript"),
    "vendor/leaflet.css": ("vendor/leaflet.css", "text/css"),
    "vendor/LEAFLET-LICENSE": ("vendor/LEAFLET-LICENSE", "text/plain"),
}
TRIP_PATH = re.compile(r"/wyprawa/([A-Za-z0-9_-]{36})/(.*)")
SESSION_LIFETIME = 12 * 60 * 60


def form_text(values, key, limit, required=False):
    value = values.get(key, "").strip()
    if len(value) > limit or required and not value:
        raise ValueError(f"Wypełnij wymagane pola. Maksymalna długość tego pola to {limit} znaków.")
    return value


def media_name(values, kind, required=False):
    normalized = {"name": values.get("name", "").replace("\r\n", "\n").replace("\r", "\n")}
    return form_text(normalized, "name", media_name_limit(kind), required)


def place_fields(values):
    category = values.get("category")
    if category not in TAGS:
        raise ValueError("Wybierz kategorię z listy.")
    lat, lng = (values.get(key, "").strip() for key in ("latitude", "longitude"))
    if bool(lat) != bool(lng):
        raise ValueError("Podaj obie współrzędne albo zostaw oba pola puste.")
    if lat and lng:
        lat, lng = float(lat), float(lng)
        if not math.isfinite(lat) or not math.isfinite(lng) or abs(lat) > 90 or abs(lng) > 180:
            raise ValueError("Sprawdź zakres współrzędnych geograficznych.")
    country = values.get("country", "")
    region = values.get("region", "")
    if country not in ("", *REGIONS) or region and region not in REGIONS.get(country, ("", ()))[1]:
        raise ValueError("Wybierz region należący do wybranego kraju.")
    return (
        form_text(values, "name", 120, True), category, form_text(values, "description", 16000),
        lat if lat != "" else None, lng if lng != "" else None,
        form_text(values, "local_name", 120), country, region,
        form_text(values, "historical_sources", 16000),
    )


class Application(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, db, password, secure_cookie, demo):
        self.db = db
        self.password = password.encode()
        self.secure_cookie = secure_cookie
        self.demo = demo
        self.sessions = {}
        self.login_failures = {}
        self.access_lock = Lock()
        super().__init__(address, Handler)

    def start_session(self):
        session = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24)
        with self.access_lock:
            now = time.monotonic()
            self.sessions = {key: data for key, data in self.sessions.items() if data[1] > now}
            self.sessions[session] = (csrf, now + SESSION_LIFETIME)
        return session

    def session_key(self, token):
        with self.access_lock:
            entry = self.sessions.get(token)
            return entry[0] if entry and entry[1] > time.monotonic() else None

    def verify_login(self, client, password):
        with self.access_lock:
            now = time.monotonic()
            self.login_failures = {key: values for key, values in self.login_failures.items() if values and values[-1] > now - 60}
            failures = self.login_failures.setdefault(client, deque())
            while failures and failures[0] <= now - 60:
                failures.popleft()
            if len(failures) >= 10:
                return None
            if hmac.compare_digest(self.password, password.encode()):
                self.login_failures.pop(client, None)
                return True
            failures.append(now)
            return False


class Handler(BaseHTTPRequestHandler):
    def log_request(self, *args):
        # Keep access links, form endpoints and upload identifiers out of logs.
        pass

    def response(self, status, body=b"", mime="text/html", extra=None, ranges=False):
        if isinstance(body, str):
            body = body.encode()
        headers = dict(extra or {})
        if ranges and self.headers.get("Range") and status == 200:
            whole = len(body)
            match = re.fullmatch(r"bytes=(\d{0,16})-(\d{0,16})", self.headers["Range"])
            if match and any(match.groups()):
                first, last = match.groups()
                start = int(first) if first else max(0, whole - int(last))
                end = min(int(last), whole - 1) if first and last else whole - 1
                if start <= end:
                    status, body = 206, body[start:end + 1]
                    headers["Content-Range"] = f"bytes {start}-{end}/{whole}"
                else:
                    status, body = 416, b""
            else:
                status, body = 416, b""
            if status == 416:
                headers["Content-Range"] = f"bytes */{whole}"
        self.send_response(status)
        self.send_header("Content-Type", mime + ("; charset=utf-8" if mime.startswith("text/") or "json" in mime else ""))
        streaming = hasattr(body, "read")
        if streaming:
            length = body.seek(0, os.SEEK_END)
            body.seek(0)
        else:
            length = len(body)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "strict-origin")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data: https://tile.openstreetmap.org; "
                         "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if ranges:
            self.send_header("Accept-Ranges", "bytes")
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD" and body:
            try:
                if streaming:
                    shutil.copyfileobj(body, self.wfile)
                else:
                    self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def redirect(self, url, cookie=None):
        headers = {"Location": url}
        if cookie is not None:
            token, max_age = cookie
            secure = "; Secure" if self.server.secure_cookie else ""
            headers["Set-Cookie"] = f"erti-studio={token}; Path=/studio; HttpOnly; SameSite=Lax; Max-Age={max_age}{secure}"
        self.response(303, extra=headers)

    def token(self):
        try:
            jar = cookies.SimpleCookie(self.headers.get("Cookie", ""))
            return jar["erti-studio"].value if "erti-studio" in jar else ""
        except cookies.CookieError:
            return ""

    def asset(self, value):
        file, mime = value
        self.response(200, (BASE / file).read_bytes(), mime)

    def missing(self):
        self.response(404, "Nie znaleziono tej strony lub materiału.", "text/plain")

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self.get()
        except HostedUnavailable:
            self.response(503, "Dane są chwilowo niedostępne. Spróbuj ponownie.", "text/plain")

    def get(self):
        path = urlsplit(self.path).path
        if path == "/healthz":
            return self.response(200, "ok", "text/plain")
        if path == "/":
            return self.redirect("/studio/")
        if path == "/studio":
            return self.redirect("/studio/")
        if path == "/robots.txt":
            return self.response(200, "User-agent: *\nDisallow: /\n", "text/plain")
        if path.startswith("/public/"):
            asset = PUBLIC.get(path[len("/public/"):])
            return self.asset(asset) if asset else self.missing()

        with closing(connect(self.server.db)) as db:
            if path == "/demo/" and self.server.demo:
                trip = db.execute("SELECT token FROM trips WHERE id=(SELECT CAST(value AS BIGINT) FROM meta WHERE key='demo-trip')").fetchone()
                return self.redirect(f'/wyprawa/{trip["token"]}/') if trip else self.missing()
            participant = TRIP_PATH.fullmatch(path)
            if participant:
                return self.participant_get(db, *participant.groups())
            if not path.startswith("/studio/"):
                return self.missing()
            key = self.server.session_key(self.token())
            if not key:
                if path in ("/studio/", "/studio/login"):
                    return self.response(200, views.login())
                return self.response(401, views.login("Zaloguj się, aby otworzyć panel."))
            return self.studio_get(db, path, key)

    def participant_get(self, db, token, resource):
        trip = db.execute("SELECT * FROM trips WHERE token=?", (token,)).fetchone()
        if not trip:
            return self.missing()
        if resource in PWA:
            return self.asset(PWA[resource])
        if resource == "guide.json":
            return self.response(200, json.dumps(guide_for(db, trip), ensure_ascii=False), "application/json")
        if resource.startswith("files/"):
            asset = authorized_media(db, trip["id"], resource.removeprefix("files/"))
            if asset:
                return self.send_media(db, asset)
        return self.missing()

    def send_media(self, db, asset):
        mime = MIME[asset["ext"]]
        byte_range = self.headers.get("Range", "")
        if getattr(db, "hosted", False) and asset["storage_key"]:
            simple = re.fullmatch(r"bytes=(\d{0,16})-(\d{0,16})", byte_range)
            requested = byte_range if simple and any(simple.groups()) else None
            status, received, body = db.storage.download(asset["storage_key"], requested)
            if status in (206, 416):
                content_range = next((value for name, value in received.items()
                                      if name.lower() == "content-range"), None)
                headers = {"Content-Range": content_range} if content_range else None
                return self.response(status, body, mime, extra=headers, ranges=True)
            return self.response(200, body, mime, ranges=True)
        return self.response(200, content_bytes(asset), mime, ranges=True)

    def studio_get(self, db, path, key):
        if path in ("/studio/", "/studio/login"):
            return self.response(200, views.dashboard(db, key))
        if path == "/studio/atlas":
            return self.response(200, views.atlas_view(db, key, self.query()))
        if path == "/studio/backup":
            return self.response(200, views.backup_view(key))
        if path == "/studio/backup/export":
            with tempfile.TemporaryFile() as output:
                make_backup(db, output)
                filename = time.strftime("Erti-Pocket-%Y-%m-%d.zip")
                return self.response(200, output, "application/zip", {"Content-Disposition": f'attachment; filename="{filename}"'})
        if path == "/studio/geocode":
            return self.geocode(db)
        trip = re.fullmatch(r"/studio/trip/(\d{1,15})", path)
        if trip:
            item = db.execute("SELECT * FROM trips WHERE id=?", trip.groups()).fetchone()
            return self.response(200, views.trip_detail(db, item, key)) if item else self.missing()
        place = re.fullmatch(r"/studio/place/(\d{1,15})(?:/media/([a-f0-9]{32}))?", path)
        if place:
            location, media = place.groups()
            if media:
                asset = db.execute("SELECT * FROM media WHERE place_id=? AND id=?", (location, media)).fetchone()
                return self.send_media(db, asset) if asset else self.missing()
            item = db.execute("SELECT * FROM places WHERE id=?", (location,)).fetchone()
            return self.response(200, views.place_detail(db, item, key)) if item else self.missing()
        return self.missing()

    def query(self):
        return parse_qs(urlsplit(self.path).query, keep_blank_values=True)

    def json_response(self, status, value):
        self.response(status, json.dumps(value, ensure_ascii=False), "application/json")

    def geocode(self, db):
        args = self.query()
        try:
            return self.json_response(200, lookup(db, args.get("q", [""])[0], args.get("country", [""])[0]))
        except TimeoutError:
            return self.json_response(429, {"error": "Wyszukiwarka nie odpowiedziała. Spróbuj za chwilę lub ustaw pinezkę na mapie."})
        except (OSError, ValueError, TypeError, AttributeError):
            return self.json_response(503, {"error": "Wyszukiwanie jest chwilowo niedostępne. Możesz ustawić pinezkę na mapie."})

    def import_archive(self, key):
        if not hmac.compare_digest(key.encode(), self.headers.get("X-Erti-CSRF", "").encode()):
            return self.json_response(403, {"error": "Odśwież formularz i spróbuj ponownie."})
        if self.headers.get("X-Erti-Restore") != "replace":
            return self.json_response(400, {"error": "Potwierdź zastąpienie istniejącej bazy."})
        try:
            remaining = int(self.headers.get("Content-Length", "0"))
            if not 0 < remaining <= MAX_BYTES:
                raise ValueError("Kopia jest pusta lub przekracza limit rozmiaru.")
            with tempfile.TemporaryFile() as source:
                while remaining:
                    chunk = self.rfile.read(min(remaining, 1024 * 1024))
                    if not chunk:
                        raise ValueError("Przesyłanie kopii zostało przerwane.")
                    source.write(chunk)
                    remaining -= len(chunk)
                source.seek(0)
                with closing(connect(self.server.db)) as db:
                    restore_backup(db, source)
        except HostedUnavailable:
            return self.json_response(503, {"error": "Magazyn danych jest chwilowo niedostępny."})
        except ValueError as error:
            return self.json_response(400, {"error": str(error)})
        return self.json_response(200, {"ok": True})

    def read_form(self):
        length = int(self.headers.get("Content-Length", "0"))
        mime = self.headers.get_content_type()
        limit = UPLOAD_LIMIT * 4 + 128 * 1024 if mime == "multipart/form-data" else 128 * 1024
        if not 0 < length <= limit:
            raise ValueError("Formularz jest pusty albo pliki przekraczają łącznie 160 MB.")
        if mime == "multipart/form-data" and isinstance(self.server.db, HostedDatabase):
            from hosted_upload import read_multipart
            return read_multipart(self.rfile, self.headers["Content-Type"], length)
        raw = self.rfile.read(length)
        if mime == "application/x-www-form-urlencoded":
            values = parse_qs(raw.decode(), keep_blank_values=True, max_num_fields=24)
            return {key: value[0] for key, value in values.items()}, {}
        if mime != "multipart/form-data":
            raise ValueError("Nieobsługiwany formularz.")
        parts = BytesParser(policy=default).parsebytes(
            b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + raw
        )
        values, media = {}, {}
        size = 0
        for part in parts.iter_parts():
            name = part.get_param("name", header="content-disposition")
            filename = part.get_filename()
            data = part.get_payload(decode=True) or b""
            if name in ("media", "photos", "recordings") and filename:
                size += len(data)
                if not data or len(data) > UPLOAD_LIMIT or size > UPLOAD_LIMIT * 4:
                    raise ValueError("Prześlij do 40 MB na plik i do 160 MB łącznie.")
                media.setdefault(name, []).append((filename, data))
            elif name in ("csrf", "name", "category", "latitude", "longitude", "description",
                          "local_name", "country", "region", "historical_sources"):
                values[name] = data.decode()
        return values, media

    def do_POST(self):
        path = urlsplit(self.path).path
        if not path.startswith("/studio/"):
            return self.missing()
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self.response(403, "Formularz musi pochodzić ze Studio.", "text/plain")
        key = self.server.session_key(self.token())
        if path != "/studio/login" and not key:
            return self.response(401, views.login("Zaloguj się, aby otworzyć panel."))
        if path == "/studio/backup/import":
            return self.import_archive(key)
        media = {}
        try:
            values, media = self.read_form()
            if path == "/studio/login":
                accepted = self.server.verify_login(self.client_address[0], values.get("password", ""))
                if accepted is None:
                    return self.response(429, views.login("Za dużo prób. Spróbuj ponownie za minutę."))
                if not accepted:
                    return self.response(401, views.login("Nieprawidłowe hasło."))
                return self.redirect("/studio/", (self.server.start_session(), SESSION_LIFETIME))
            if not hmac.compare_digest(key.encode(), values.get("csrf", "").encode()):
                return self.response(403, "Odśwież formularz i spróbuj ponownie.", "text/plain")
            if path == "/studio/logout":
                with self.server.access_lock:
                    self.server.sessions.pop(self.token(), None)
                return self.redirect("/studio/", ("", 0))
            with closing(connect(self.server.db)) as db, db:
                if getattr(db, "hosted", False):
                    db.begin_write()
                location = self.mutate(db, path, values, media)
            return self.redirect(location) if location else self.missing()
        except HostedUnavailable:
            return self.response(503, "Dane są chwilowo niedostępne. Spróbuj ponownie.", "text/plain")
        except (ValueError, UnicodeError) as error:
            prior = urlsplit(self.headers.get("Referer", "")).path
            back = prior if re.fullmatch(r"/studio/(?:atlas|trip/\d+|place/\d+)?", prior) else "/studio/"
            body = f'<section class="panel login-panel"><h1>Sprawdź formularz</h1><a class="button" href="{back}">Wróć do Studio</a></section>'
            return self.response(400, views.layout("Sprawdź formularz", body, key, message=str(error)))
        finally:
            for files in media.values():
                for _, uploaded in files:
                    if hasattr(uploaded, "close"):
                        uploaded.close()

    def mutate(self, db, path, values, media):
        if path == "/studio/trip/new":
            trip = new_trip(db, form_text(values, "name", 100, True))
            return f"/studio/trip/{trip}"
        if path == "/studio/place/new":
            cursor = db.execute("""INSERT INTO places
                (name,category,description,latitude,longitude,local_name,country,region,historical_sources,description_format)
                VALUES (?,?,?,?,?,?,?,?,?,'markdown') RETURNING id""", place_fields(values))
            place_id = cursor.fetchone()["id"]
            for field, kind in (("photos", "photo"), ("recordings", "audio")):
                self.add_media(db, place_id, kind, media.get(field, []))
            return f"/studio/place/{place_id}"
        trip = re.fullmatch(r"/studio/trip/(\d{1,15})/(.+)", path)
        if trip:
            return self.edit_trip(db, *trip.groups(), values)
        place = re.fullmatch(r"/studio/place/(\d{1,15})(?:/(.+))?", path)
        if place:
            return self.edit_place(db, *place.groups(), values, media)
        return None

    def edit_trip(self, db, trip_id, action, values):
        if not db.execute("SELECT 1 FROM trips WHERE id=?", (trip_id,)).fetchone():
            return None
        root = f"/studio/trip/{trip_id}"
        if action == "rename":
            db.execute("UPDATE trips SET name=? WHERE id=?", (form_text(values, "name", 100, True), trip_id))
        elif action == "renew":
            db.execute("UPDATE trips SET token=? WHERE id=?", (secrets.token_urlsafe(27), trip_id))
        elif action == "day/new":
            new_day(db, trip_id, form_text(values, "name", 100))
        else:
            day = re.fullmatch(r"day/(\d{1,15})/(.+)", action)
            if not day:
                return None
            day_id, op = day.groups()
            if not db.execute("SELECT 1 FROM days WHERE id=? AND trip_id=?", (day_id, trip_id)).fetchone():
                return None
            if not self.edit_day(db, trip_id, day_id, op, values):
                return None
        return root

    def edit_day(self, db, trip_id, day_id, op, values):
        if op == "rename":
            db.execute("UPDATE days SET name=? WHERE id=?", (form_text(values, "name", 100), day_id))
        elif op == "remove":
            db.execute("DELETE FROM days WHERE id=?", (day_id,))
        elif op in ("up", "down"):
            self.reorder(db, "days", "trip_id", trip_id, "id", int(day_id), op)
        elif op == "add":
            item = values.get("place", "")
            if not re.fullmatch(r"\d{1,15}", item) or not db.execute("SELECT 1 FROM places WHERE id=?", (item,)).fetchone():
                raise ValueError("Wybierz miejsce z Atlasu Erti.")
            db.execute("""INSERT INTO itinerary VALUES
                       (?,?,(SELECT COALESCE(MAX(sort),0)+1 FROM itinerary WHERE day_id=?))
                       ON CONFLICT (day_id,place_id) DO NOTHING""", (day_id, item, day_id))
        else:
            place = re.fullmatch(r"place/(\d{1,15})/(remove|up|down)", op)
            if not place:
                return False
            item, operation = place.groups()
            if operation == "remove":
                db.execute("DELETE FROM itinerary WHERE day_id=? AND place_id=?", (day_id, item))
            else:
                self.reorder(db, "itinerary", "day_id", day_id, "place_id", int(item), operation)
        return True

    @staticmethod
    def reorder(db, table, owner_col, owner, key, item, direction):
        ids = [row[key] for row in db.execute(
            f"SELECT {key} FROM {table} WHERE {owner_col}=? ORDER BY sort,{key}", (owner,)
        )]
        if item not in ids:
            return
        index = ids.index(item)
        neighbor = index + (-1 if direction == "up" else 1)
        if 0 <= neighbor < len(ids):
            ids[index], ids[neighbor] = ids[neighbor], ids[index]
            db.executemany(f"UPDATE {table} SET sort=? WHERE {owner_col}=? AND {key}=?",
                           [(sort, owner, value) for sort, value in enumerate(ids, 1)])

    @staticmethod
    def add_media(db, place_id, kind, files, title=""):
        for filename, uploaded in files:
            data = uploaded.read() if hasattr(uploaded, "read") else uploaded
            ext = file_format(data, kind)
            fallback = Path(filename.replace(chr(92), "/")).stem[:150] or "Plik"
            label = title if title and len(files) == 1 else fallback
            if getattr(db, "hosted", False):
                key = db.upload(data, MIME[ext])
                db.execute("INSERT INTO media (id,place_id,kind,ext,name,storage_key) VALUES (?,?,?,?,?,?)",
                           (secrets.token_hex(16), place_id, kind, ext, label, key))
            else:
                db.execute("INSERT INTO media (id,place_id,kind,ext,name,data) VALUES (?,?,?,?,?,?)",
                           (secrets.token_hex(16), place_id, kind, ext, label, data))

    def edit_place(self, db, place_id, action, values, media):
        if not db.execute("SELECT 1 FROM places WHERE id=?", (place_id,)).fetchone():
            return None
        root = f"/studio/place/{place_id}"
        if not action:
            fields = place_fields(values)
            db.execute("""UPDATE places SET description_format=CASE
                       WHEN description=? THEN description_format ELSE 'markdown' END,
                       name=?,category=?,description=?,latitude=?,longitude=?,local_name=?,country=?,region=?,
                       historical_sources=? WHERE id=?""", (fields[2], *fields, place_id))
        elif action in ("photo", "audio"):
            files = media.get("media", [])
            if not files:
                raise ValueError("Wybierz pliki do przesłania.")
            self.add_media(db, place_id, action, files, media_name(values, action))
        else:
            matched = re.fullmatch(r"media/([a-f0-9]{32})/(rename|replace|remove)", action)
            if not matched:
                return None
            asset_id, operation = matched.groups()
            asset = db.execute("SELECT * FROM media WHERE id=? AND place_id=?", (asset_id, place_id)).fetchone()
            if not asset:
                return None
            if operation == "remove":
                if getattr(db, "hosted", False):
                    db.retire(asset["storage_key"])
                db.execute("DELETE FROM media WHERE id=?", (asset_id,))
            elif operation == "rename":
                db.execute("UPDATE media SET name=? WHERE id=?", (media_name(values, asset["kind"], True), asset_id))
            else:
                files = media.get("media", [])
                if len(files) != 1:
                    raise ValueError("Wybierz jeden plik zastępczy.")
                _, uploaded = files[0]
                data = uploaded.read() if hasattr(uploaded, "read") else uploaded
                ext = file_format(data, asset["kind"])
                if getattr(db, "hosted", False):
                    key = db.upload(data, MIME[ext])
                    db.retire(asset["storage_key"])
                    db.execute("UPDATE media SET id=?,ext=?,data=NULL,storage_key=?,demo_name=NULL WHERE id=?",
                               (secrets.token_hex(16), ext, key, asset_id))
                else:
                    db.execute("UPDATE media SET id=?,ext=?,data=?,demo_name=NULL WHERE id=?",
                               (secrets.token_hex(16), ext, data, asset_id))
        return root


def password_from(state):
    configured = os.environ.get("ERTI_STUDIO_PASSWORD")
    if configured is not None:
        if len(configured) < 16:
            raise SystemExit("ERTI_STUDIO_PASSWORD musi mieć co najmniej 16 znaków.")
        return configured
    path = state / "studio-password.txt"
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(secrets.token_urlsafe(24) + "\n")
    except FileExistsError:
        pass
    return path.read_text().strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "3000")))
    parser.add_argument("--state-dir", type=Path, default=BASE / ".erti-state")
    parser.add_argument("--secure-cookie", action="store_true", help="Wymagaj HTTPS dla sesji Studio.")
    parser.add_argument("--demo", action="store_true", help="Dodaj publiczne zdjęcia i próbne wyprawy.")
    args = parser.parse_args()
    args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    hosted = HostedDatabase.from_env()
    if os.environ.get("ERTI_REQUIRE_HOSTED") and not hosted:
        raise SystemExit("Ustaw ERTI_DATABASE_URL. Wdrożenie wymaga trwałej bazy.")
    if hosted:
        if not os.environ.get("ERTI_STUDIO_PASSWORD") or args.demo:
            raise SystemExit("Wdrożenie wymaga ERTI_STUDIO_PASSWORD i uruchomienia bez --demo.")
        data = hosted
        hosted.initialize()
    else:
        data = args.state_dir / "erti.sqlite"
        initialize(data, args.demo)
    server = Application((args.host, args.port), data, password_from(args.state_dir),
                         args.secure_cookie or bool(hosted), args.demo)
    print(f"Erti Pocket działa na porcie {server.server_port}. Studio: /studio/.", flush=True)
    if not os.environ.get("ERTI_STUDIO_PASSWORD"):
        print(f"Hasło Studio zapisano w {args.state_dir / 'studio-password.txt'}", flush=True)
    with server:
        server.serve_forever()


if __name__ == "__main__":
    main()
