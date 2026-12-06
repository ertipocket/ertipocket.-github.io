"""Atlas fields and the description format shared with participant cards."""
import re
import unicodedata
from html import escape
from urllib.parse import urlsplit

REGIONS = {
    "GE": ("Gruzja", ("Abchazja", "Adżaria", "Guria", "Imeretia", "Kachetia", "Kwemo Kartli",
                      "Mccheta-Mtianetia", "Megrelia-Górna Swanetia", "Racza-Leczchumi i Dolna Swanetia",
                      "Samcche-Dżawachetia", "Szida Kartli", "Tbilisi")),
    "AM": ("Armenia", ("Aragacotn", "Ararat", "Armawir", "Erywań", "Gegharkunik", "Kotajk",
                        "Lori", "Szirak", "Sjunik", "Tawusz", "Wajoc Dzor")),
}
PLACE_COLUMNS = {
    "local_name": "TEXT NOT NULL DEFAULT ''",
    "country": "TEXT NOT NULL DEFAULT ''",
    "region": "TEXT NOT NULL DEFAULT ''",
    "description_format": "TEXT NOT NULL DEFAULT 'plain'",
    "historical_sources": "TEXT NOT NULL DEFAULT ''",
}
INLINE = re.compile(r"\*\*([^*\n]+)\*\*|\[([^\[\]\n]+)\]\(([^\s()]+)\)")


def search_key(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("ł", "l"))
    return "".join(char for char in text if not unicodedata.combining(char))


def safe_link(url):
    try:
        parts = urlsplit(url)
        return parts.scheme in ("https", "http") and bool(parts.hostname) and not parts.username and not parts.password
    except ValueError:
        return False


def inline_markup(text):
    parts = []
    end = 0
    for match in INLINE.finditer(text):
        parts.append(escape(text[end:match.start()]))
        bold, label, url = match.groups()
        if bold:
            parts.append(f"<strong>{escape(bold)}</strong>")
        elif safe_link(url):
            parts.append(f'<a href="{escape(url, quote=True)}">{escape(label)}</a>')
        else:
            parts.append(escape(match.group()))
        end = match.end()
    return "".join(parts) + escape(text[end:])


def description_html(text, mode):
    if mode != "markdown":
        return f'<p class="place-description">{escape(text)}</p>' if text else ""
    paragraphs, lines = [], []
    for line in [*text.splitlines(), ""]:
        heading = re.fullmatch(r"(##|###)\s+(.+)", line)
        if heading or not line.strip():
            if lines:
                paragraphs.append("<p>" + "<br>".join(map(inline_markup, lines)) + "</p>")
                lines.clear()
            if heading:
                level = len(heading[1]) + 1
                paragraphs.append(f"<h{level}>{inline_markup(heading[2])}</h{level}>")
        else:
            lines.append(line)
    return "".join(paragraphs)
