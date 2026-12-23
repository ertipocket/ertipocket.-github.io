"""Versioned ZIP backup. Restore validates data before replacing it in one transaction."""
import json
import math
import os
import re
import sqlite3
import tempfile
import zlib
from contextlib import closing
from zipfile import ZIP_DEFLATED, ZipFile, BadZipFile

from atlas import PLACE_COLUMNS, REGIONS
from studio_store import MIME, TAGS, PUBLIC_PHOTOS, UPLOAD_LIMIT, content_bytes, file_format, initialize, connect, media_name_limit

TABLES = {
    "meta": ("key", "value"),
    "places": ("id", "name", "category", "description", "latitude", "longitude", *PLACE_COLUMNS),
    "trips": ("id", "token", "name"),
    "days": ("id", "trip_id", "sort", "name"),
    "itinerary": ("day_id", "place_id", "sort"),
    "media": ("id", "place_id", "kind", "ext", "name", "demo_name"),
}
MAX_BYTES = int(os.environ.get("ERTI_BACKUP_MAX_BYTES", 2 * 1024**3))
MANIFEST_LIMIT = 24 * 1024**2


def make_backup(db, destination):
    hosted = getattr(db, "hosted", False)
    db.execute("BEGIN")
    if hosted:
        db.execute("SELECT pg_advisory_xact_lock_shared(711329115)")
    document = {"version": 1, "tables": {}}
    try:
        with ZipFile(destination, "w", allowZip64=True) as archive:
            for table, columns in TABLES.items():
                document["tables"][table] = [[row[column] for column in columns]
                                              for row in db.execute(f"SELECT {','.join(columns)} FROM {table}")]
            for media in db.execute("SELECT * FROM media"):
                archive.writestr(f"media/{media['id']}", content_bytes(media, db))
            archive.writestr("erti-pocket.json", json.dumps(document, ensure_ascii=False), compress_type=ZIP_DEFLATED)
    finally:
        db.rollback()


def required(condition):
    if not condition:
        raise ValueError("Kopia Erti Pocket jest uszkodzona lub ma nieobsługiwany format.")


def valid_row(table, row):
    required(isinstance(row, list) and len(row) == len(TABLES[table]))
    item = dict(zip(TABLES[table], row))
    for field in ("id", "trip_id", "day_id", "place_id", "sort"):
        if field in item and not (table == "media" and field == "id"):
            required(type(item[field]) is int and 0 < item[field] < 10**15)
    for field, limit in (("name", 150), ("key", 100), ("value", 200), ("region", 100), ("local_name", 120),
                         ("description", 16000), ("historical_sources", 16000)):
        if field in item:
            if field == "name" and table == "media":
                limit = media_name_limit(item["kind"])
            required(isinstance(item[field], str) and len(item[field]) <= limit)
    if table == "places":
        required(item["category"] in TAGS and item["country"] in ("", *REGIONS)
                 and item["description_format"] in ("plain", "markdown"))
        lat, lng = item["latitude"], item["longitude"]
        required((lat is None and lng is None) or (
            type(lat) in (int, float) and type(lng) in (int, float)
            and math.isfinite(lat) and math.isfinite(lng) and abs(lat) <= 90 and abs(lng) <= 180))
    elif table == "trips":
        required(isinstance(item["token"], str) and re.fullmatch(r"[A-Za-z0-9_-]{36}", item["token"]))
    elif table == "media":
        required(isinstance(item["id"], str) and re.fullmatch(r"[a-f0-9]{32}", item["id"]))
        required(item["kind"] in ("photo", "audio") and item["demo_name"] in (None, *PUBLIC_PHOTOS))
    return item


def insert_rows(db, table, columns, rows):
    db.executemany(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})", rows)


def restore_backup(db, source):
    try:
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "validate.sqlite")
            initialize(path, demo=False)
            with closing(connect(path)) as staged, staged, ZipFile(source) as archive:
                files = archive.infolist()
                names = {info.filename for info in files}
                required(len(files) == len(names) and "erti-pocket.json" in names)
                required(sum(info.file_size for info in files) <= MAX_BYTES and archive.getinfo("erti-pocket.json").file_size <= MANIFEST_LIMIT)
                document = json.loads(archive.read("erti-pocket.json"))
                required(document["version"] == 1 and set(document["tables"]) == set(TABLES))
                used = {"erti-pocket.json"}
                for table, columns in TABLES.items():
                    rows = document["tables"][table]
                    required(isinstance(rows, list))
                    for row in rows:
                        item = valid_row(table, row)
                        if table != "media":
                            insert_rows(staged, table, columns, [row])
                            continue
                        entry = f"media/{item['id']}"
                        required(entry in names and archive.getinfo(entry).file_size <= UPLOAD_LIMIT)
                        raw = archive.read(entry)
                        required(file_format(raw, item["kind"]) == item["ext"])
                        insert_rows(staged, table, (*columns, "data"), [(*row, raw)])
                        used.add(entry)
                required(used == names)
            if getattr(db, "hosted", False):
                return restore_hosted(db, path)
            with db:
                db.execute("ATTACH DATABASE ? AS restored", (path,))
                db.execute("BEGIN IMMEDIATE")
                for table in reversed(TABLES):
                    db.execute(f"DELETE FROM main.{table}")
                for table, columns in TABLES.items():
                    names = ",".join((*columns, "data") if table == "media" else columns)
                    db.execute(f"INSERT INTO main.{table} ({names}) SELECT {names} FROM restored.{table}")
    except (BadZipFile, KeyError, TypeError, OverflowError, sqlite3.IntegrityError, NotImplementedError, RuntimeError, zlib.error, EOFError) as error:
        raise ValueError("Kopia Erti Pocket jest uszkodzona lub ma nieobsługiwany format.") from error


def restore_hosted(db, staged_path):
    with closing(connect(staged_path)) as staged, db:
        db.begin_write()
        db.execute("""INSERT INTO media_cleanup SELECT storage_key FROM media
                    WHERE storage_key IS NOT NULL ON CONFLICT DO NOTHING""")
        for table in reversed(TABLES):
            db.execute(f"DELETE FROM {table}")
        for table, columns in TABLES.items():
            cursor = staged.execute(f"SELECT {','.join(columns)}{',data' if table == 'media' else ''} FROM {table}")
            if table == "media":
                for row in cursor:
                    key = db.upload(row["data"], MIME[row["ext"]])
                    insert_rows(db, table, (*columns, "storage_key"), [(*[row[column] for column in columns], key)])
            else:
                insert_rows(db, table, columns, ([row[column] for column in columns] for row in cursor))
        for table in ("places", "trips", "days"):
            db.execute(f"""SELECT setval(pg_get_serial_sequence('erti.{table}', 'id'),
                       COALESCE(MAX(id), 1), COUNT(*) > 0) FROM {table}""")
