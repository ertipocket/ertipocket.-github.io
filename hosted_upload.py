"""Bound the memory used to parse large mobile uploads on the free web instance."""
from tempfile import SpooledTemporaryFile

from python_multipart.multipart import MultipartParser, parse_options_header

from studio_store import UPLOAD_LIMIT

FIELDS = {"csrf", "name", "category", "latitude", "longitude", "description",
          "local_name", "country", "region", "historical_sources"}
FILES = {"media", "photos", "recordings"}


def read_multipart(stream, content_type, remaining):
    _, options = parse_options_header(content_type)
    boundary = options.get(b"boundary")
    if not boundary or len(boundary) > 200:
        raise ValueError("Nieprawidłowy formularz.")
    values, uploads = {}, {}
    total = 0
    data = None
    finished = False
    headers = {}

    def begin():
        nonlocal data, name, filename, size, key, value
        headers.clear()
        data = None
        name = filename = ""
        size = 0
        key = bytearray()
        value = bytearray()

    def header_field(buffer, start, end):
        key.extend(buffer[start:end])

    def header_value(buffer, start, end):
        value.extend(buffer[start:end])

    def header_end():
        headers[bytes(key).lower()] = bytes(value)
        key.clear()
        value.clear()

    def headers_finished():
        nonlocal name, filename, data
        _, fields = parse_options_header(headers.get(b"content-disposition", b""))
        name = fields.get(b"name", b"").decode("utf-8")
        filename = fields.get(b"filename", b"").decode("utf-8")
        if name in FIELDS or name in FILES and filename:
            data = SpooledTemporaryFile(max_size=128 * 1024)

    def chunk(buffer, start, end):
        nonlocal size, total
        if data is None:
            return
        size += end - start
        maximum = UPLOAD_LIMIT if name in FILES else 128 * 1024
        if name in FILES:
            total += end - start
        if size > maximum or total > UPLOAD_LIMIT * 4:
            raise ValueError("Prześlij do 40 MB na plik i do 160 MB łącznie.")
        data.write(buffer[start:end])

    def part_end():
        nonlocal data
        if data is None:
            return
        data.seek(0)
        if name in FILES and not size:
            raise ValueError("Przesłany plik jest pusty.")
        if name in FILES:
            uploads.setdefault(name, []).append((filename, data))
        else:
            values[name] = data.read().decode()
            data.close()
        data = None

    def mark_end():
        nonlocal finished
        finished = True

    name = filename = ""
    size = 0
    key, value = bytearray(), bytearray()
    parser = MultipartParser(boundary, {
        "on_part_begin": begin, "on_header_field": header_field, "on_header_value": header_value,
        "on_header_end": header_end, "on_headers_finished": headers_finished,
        "on_part_data": chunk, "on_part_end": part_end, "on_end": mark_end,
    })
    try:
        while remaining:
            block = stream.read(min(remaining, 64 * 1024))
            if not block:
                raise ValueError("Przesyłanie formularza zostało przerwane.")
            parser.write(block)
            remaining -= len(block)
        parser.finalize()
        if not finished:
            raise ValueError("Nie udało się odczytać całego formularza.")
        return values, uploads
    except BaseException:
        for files in uploads.values():
            for _, upload in files:
                upload.close()
        raise
    finally:
        if data is not None:
            data.close()
