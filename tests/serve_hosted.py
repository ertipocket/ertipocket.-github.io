"""Run the browser smoke suite against real local Postgres and fake object storage."""
import os
import signal
import sys
from contextlib import closing
from tempfile import TemporaryFile
from pathlib import Path

import pgserver

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backup import make_backup, restore_backup
from hosted_store import HostedDatabase
from server import Application
from studio_store import connect, initialize


class LocalStorage:
    def __init__(self, path):
        self.path = path
        path.mkdir()

    def ensure_bucket(self):
        pass

    def upload(self, key, body, mime):
        with (self.path / key).open("xb") as file:
            file.write(body)

    def download(self, key, byte_range=None):
        return 200, {}, (self.path / key).read_bytes()

    def remove(self, key):
        (self.path / key).unlink(missing_ok=True)


def stop(*args):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    state = Path(sys.argv[1])
    try:
        with pgserver.get_server(state / "postgres") as postgres:
            hosted = HostedDatabase(postgres.get_uri(), LocalStorage(state / "objects"), {"sslmode": "disable"})
            hosted.initialize()
            existing = state / "existing.sqlite"
            initialize(existing, demo=True)
            with TemporaryFile() as transfer:
                with closing(connect(existing)) as source:
                    make_backup(source, transfer)
                transfer.seek(0)
                with closing(hosted.connect()) as target:
                    restore_backup(target, transfer)
            with Application(("127.0.0.1", 0), hosted, os.environ["ERTI_STUDIO_PASSWORD"], False, True) as app:
                print(f"Erti Pocket działa na porcie {app.server_port}.", flush=True)
                app.serve_forever()
    except KeyboardInterrupt:
        pass
