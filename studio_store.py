"""Persistent Atlas and trip data. Uploaded media live in the app's private database."""

import re
import secrets
import sqlite3
from pathlib import Path

from atlas import PLACE_COLUMNS, REGIONS, description_html

TAGS = {
    "church": ("⛪", "Świątynia", "#8057a2"),
    "castle": ("🏰", "Twierdza", "#b8642e"),
    "bath": ("♨️", "Łaźnia", "#b74265"),
    "wine": ("🍷", "Wino", "#a33458"),
    "food": ("🥟", "Jedzenie", "#aa6b19"),
    "cave": ("🦇", "Jaskinia", "#3e507b"),
    "other": ("📍", "Inne", "#317366"),
}
PUBLIC_PHOTOS = {
    "tbilisi.webp": (
        "Giorgi Balakhadze · CC BY-SA 4.0",
        "https://commons.wikimedia.org/wiki/File:Old_Tbilisi_from_Metekhi,_Georgia.jpg",
        "https://creativecommons.org/licenses/by-sa/4.0/",
    ),
    "kazbegi.webp": (
        "Vyacheslav Argenberg · CC BY 4.0",
        "https://commons.wikimedia.org/wiki/File:Gergeti_Trinity_Church_and_Kuru_mountain_range_as_seen_from_Kazbek_slopes,_Georgia.jpg",
        "https://creativecommons.org/licenses/by/4.0/",
    ),
    "kakheti.webp": (
        "Bernard Gagnon · CC BY 4.0",
        "https://commons.wikimedia.org/wiki/File:View_of_Sighnaghi_01.jpg",
        "https://creativecommons.org/licenses/by/4.0/",
    ),
}
MIME = {
    "jpg": "image/jpeg", "png": "image/png", "webp": "image/webp",
    "mp3": "audio/mpeg", "wav": "audio/wav", "ogg": "audio/ogg", "m4a": "audio/mp4",
}
UPLOAD_LIMIT = 40 * 1024 * 1024
PHOTO_CAPTION_LIMIT = 1500
AUDIO_TITLE_LIMIT = 150


def media_name_limit(kind):
    return PHOTO_CAPTION_LIMIT if kind == "photo" else AUDIO_TITLE_LIMIT

BASE = Path(__file__).resolve().parent


def connect(path):
    if hasattr(path, "connect"):
        return path.connect()
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(path, demo):
    with connect(path) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS places (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '', latitude REAL, longitude REAL
        );
        CREATE TABLE IF NOT EXISTS trips (
            id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS days (
            id INTEGER PRIMARY KEY, trip_id INTEGER NOT NULL REFERENCES trips ON DELETE CASCADE,
            sort INTEGER NOT NULL, name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS itinerary (
            day_id INTEGER NOT NULL REFERENCES days ON DELETE CASCADE,
            place_id INTEGER NOT NULL REFERENCES places ON DELETE CASCADE,
            sort INTEGER NOT NULL, PRIMARY KEY (day_id, place_id)
        );
        CREATE TABLE IF NOT EXISTS media (
            id TEXT PRIMARY KEY, place_id INTEGER NOT NULL REFERENCES places ON DELETE CASCADE,
            kind TEXT NOT NULL, ext TEXT NOT NULL, name TEXT NOT NULL,
            demo_name TEXT, data BLOB
        );
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(places)")}
        for name, declaration in PLACE_COLUMNS.items():
            if name not in columns:
                db.execute(f"ALTER TABLE places ADD COLUMN {name} {declaration}")
        db.execute("""CREATE TABLE IF NOT EXISTS geocode_cache (
            query TEXT PRIMARY KEY, expires INTEGER NOT NULL, payload TEXT NOT NULL
        )""")
        if demo and db.execute("INSERT INTO meta VALUES ('demo-seeded','1') ON CONFLICT DO NOTHING").rowcount:
            demo_id = seed_demo(db)
            db.execute("INSERT INTO meta VALUES ('demo-trip',?)", (str(demo_id),))


def new_trip(db, name):
    return db.execute(
        "INSERT INTO trips (token,name) VALUES (?,?) RETURNING id", (secrets.token_urlsafe(27), name)
    ).fetchone()["id"]


def new_day(db, trip_id, name):
    return db.execute("""
        INSERT INTO days (trip_id,sort,name) VALUES (
            ?, (SELECT COALESCE(MAX(sort),0)+1 FROM days WHERE trip_id=?), ?
        ) RETURNING id
    """, (trip_id, trip_id, name)).fetchone()["id"]


def seed_demo(db):
    rows = [
        ("Abanotubani", "bath", 41.6882, 44.8111, "tbilisi.webp"),
        ("Cerkiew w Gergeti", "church", 42.6620, 44.6200, "kazbegi.webp"),
        ("Sighnaghi", "wine", 41.6180, 45.9210, "kakheti.webp"),
    ]
    place_ids = []
    for (name, category, lat, lng, photo), region in zip(rows, ("Tbilisi", "Mccheta-Mtianetia", "Kachetia")):
        place_id = db.execute(
            "INSERT INTO places (name,category,latitude,longitude,country,region) VALUES (?,?,?,?,?,?) RETURNING id",
            (name, category, lat, lng, "GE", region),
        ).fetchone()["id"]
        db.execute(
            "INSERT INTO media (id,place_id,kind,ext,name,demo_name) VALUES (?,?,?,?,?,?)",
            (secrets.token_hex(16), place_id, "photo", "webp", name, photo),
        )
        place_ids.append(place_id)
    demo_trips = []
    for name, members in (("Tbilisi i Wielki Kaukaz", place_ids[:2]), ("Kachetia", place_ids[2:])):
        trip_id = new_trip(db, name)
        demo_trips.append(trip_id)
        for place_id in members:
            day_id = new_day(db, trip_id, "")
            db.execute("INSERT INTO itinerary VALUES (?,?,1)", (day_id, place_id))
    return demo_trips[0]


def media_for(db, place_id):
    return db.execute(
        "SELECT id,kind,ext,name,demo_name FROM media WHERE place_id=? ORDER BY kind,rowid",
        (place_id,),
    ).fetchall()


def days_for(db, trip_id):
    return db.execute(
        "SELECT id,name FROM days WHERE trip_id=? ORDER BY sort,id", (trip_id,),
    ).fetchall()


def members_for(db, day_id):
    return db.execute("""
        SELECT p.id,p.name,p.category FROM itinerary i JOIN places p ON p.id=i.place_id
        WHERE i.day_id=? ORDER BY i.sort,p.id
    """, (day_id,)).fetchall()


def guide_for(db, trip):
    places = {}
    days = []
    for day in days_for(db, trip["id"]):
        members = members_for(db, day["id"])
        days.append({"name": day["name"], "places": [item["id"] for item in members]})
        for item in members:
            key = item["id"]
            if key in places:
                continue
            row = db.execute("SELECT * FROM places WHERE id=?", (key,)).fetchone()
            icon, label, color = TAGS[row["category"]]
            media = [
                {
                    "path": f"./files/{asset['id']}.{asset['ext']}",
                    "kind": asset["kind"], "name": asset["name"],
                    "credit": PUBLIC_PHOTOS.get(asset["demo_name"]),
                }
                for asset in media_for(db, key)
            ]
            visible = ("id", "name", "category", "description", "latitude", "longitude", "local_name", "region")
            places[key] = {field: row[field] for field in visible} | {
                "description_html": description_html(row["description"], row["description_format"]),
                "country": REGIONS.get(row["country"], ("",))[0],
                "icon": icon, "label": label, "color": color, "media": media,
            }
    return {"name": trip["name"], "days": days, "places": places}


def authorized_media(db, trip_id, file):
    if not re.fullmatch(r"[a-f0-9]{32}\.[a-z0-9]+", file):
        return None
    key, ext = file.split(".")
    return db.execute("""
        SELECT m.* FROM media m WHERE m.id=? AND m.ext=? AND EXISTS (
            SELECT 1 FROM itinerary i JOIN days d ON d.id=i.day_id
            WHERE i.place_id=m.place_id AND d.trip_id=?
        )
    """, (key, ext, trip_id)).fetchone()


def content_bytes(media, db=None):
    if db is not None and getattr(db, "hosted", False) and media["storage_key"]:
        return db.storage.download(media["storage_key"])[2]
    if media["data"] is not None:
        return media["data"]
    if media["demo_name"] in PUBLIC_PHOTOS:
        return (BASE / "assets" / media["demo_name"]).read_bytes()
    raise ValueError("Brakuje danych pliku.")


def file_format(data, kind):
    if kind == "photo":
        if data.startswith(b"\xff\xd8\xff"):
            return "jpg"
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return "png"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "webp"
    elif kind == "audio":
        if data.startswith(b"ID3") or len(data) >= 2 and data[0] == 255 and data[1] & 224 == 224:
            return "mp3"
        if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
            return "wav"
        if data.startswith(b"OggS"):
            return "ogg"
        if data[4:8] == b"ftyp":
            return "m4a"
    raise ValueError("Obsługiwane formaty to JPG, PNG i WebP oraz MP3, WAV, OGG i M4A.")
