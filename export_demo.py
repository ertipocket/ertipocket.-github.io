"""Build only the public sample guide for GitHub Pages from a fresh database."""

import argparse
import json
import shutil
import tempfile
from contextlib import closing
from pathlib import Path

from server import PWA
from studio_store import BASE, authorized_media, connect, content_bytes, guide_for, initialize


def export(output):
    output.mkdir(exist_ok=True, parents=True)
    if any(output.iterdir()):
        raise SystemExit("Wybierz pusty katalog dla publicznego demo.")
    for route, (source, _) in PWA.items():
        target = output / (route or "index.html")
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(BASE / source, target)
    (output / ".nojekyll").touch()
    (output / "files").mkdir()

    with tempfile.TemporaryDirectory() as temporary:
        state = Path(temporary) / "demo.sqlite"
        initialize(state, demo=True)
        with closing(connect(state)) as db:
            trip = db.execute("SELECT * FROM trips WHERE id=(SELECT value FROM meta WHERE key='demo-trip')").fetchone()
            payload = guide_for(db, trip)
            (output / "guide.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            for place in payload["places"].values():
                for media in place["media"]:
                    path = media["path"].split("/")[-1]
                    asset = authorized_media(db, trip["id"], path)
                    (output / "files" / path).write_bytes(content_bytes(asset))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    export(parser.parse_args().output)
