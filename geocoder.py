"""Explicit, cached searches against a configurable Photon endpoint."""
import json
import math
import os
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from atlas import REGIONS

lock = threading.Lock()
last_request = 0


def lookup(db, query, country):
    global last_request
    query = " ".join(query.split())
    if not 2 <= len(query) <= 140 or country not in ("", *REGIONS):
        raise ValueError("Wpisz od 2 do 140 znaków i wybierz kraj z listy.")
    endpoint = os.environ.get("ERTI_PHOTON_URL", "https://photon.komoot.io/api/")
    key = json.dumps([endpoint, country, query.casefold()], ensure_ascii=False)
    with lock:
        now = int(time.time())
        cached = db.execute("SELECT payload FROM geocode_cache WHERE query=? AND expires>?", (key, now)).fetchone()
        if cached:
            return json.loads(cached["payload"])
        if time.monotonic() - last_request < 1:
            raise TimeoutError("Zaczekaj chwilę przed kolejnym wyszukiwaniem.")
        last_request = time.monotonic()
        boxes = {"GE": "39.9,40.9,46.8,43.7", "AM": "43.4,38.8,46.7,41.4"}
        params = {"q": query, "limit": 10}
        if country:
            params["bbox"] = boxes[country]
        request = Request(endpoint + ("&" if "?" in endpoint else "?") + urlencode(params), headers={
            "User-Agent": "ErtiPocketStudio/1.0 (interactive OpenStreetMap lookup)",
            "Accept": "application/json",
        })
        with urlopen(request, timeout=7) as response:
            document = json.loads(response.read(256 * 1024))
        results = []
        for feature in document.get("features", [])[:10]:
            location = feature.get("properties", {})
            code = str(location.get("countrycode", "")).upper()
            coords = feature.get("geometry", {}).get("coordinates", [])
            if country and code != country or len(coords) != 2:
                continue
            longitude, latitude = coords
            if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in coords):
                continue
            if abs(latitude) > 90 or abs(longitude) > 180:
                continue
            segments = dict.fromkeys(str(location[field]) for field in ("name", "city", "state", "country") if location.get(field))
            if segments:
                results.append({"label": ", ".join(segments)[:300], "latitude": latitude, "longitude": longitude})
        with db:
            db.execute("DELETE FROM geocode_cache WHERE expires<=?", (now,))
            db.execute("""INSERT INTO geocode_cache VALUES (?,?,?)
                       ON CONFLICT(query) DO UPDATE SET expires=excluded.expires,payload=excluded.payload""", (key, now + 7 * 86400, json.dumps(results)))
        return results
