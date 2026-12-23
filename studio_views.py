"""Server-rendered Studio screens and form controls."""

from html import escape

from atlas import REGIONS, search_key
from studio_store import TAGS, PHOTO_CAPTION_LIMIT, AUDIO_TITLE_LIMIT, days_for, media_for, members_for

MOUNTAIN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m2 19 6-10 3 4 4-8 7 14H2Z"/><path d="m12 11 3 2 2-1"/></svg>'


def h(value):
    return escape(str(value), quote=True)


def csrf(key):
    return f'<input type="hidden" name="csrf" value="{h(key)}">'


def form(key, action, body, class_name="", upload=False):
    encoding = ' enctype="multipart/form-data"' if upload else ""
    return f'<form class="{class_name}" action="{action}" method="post"{encoding}>{csrf(key)}{body}</form>'


def field(label, name, value="", kind="text", extra=""):
    return f'<label class="field">{label}<input type="{kind}" name="{name}" value="{h(value)}" {extra}></label>'


def media_name_field(kind, value="", required=False):
    required_attr = " required" if required else ""
    if kind == "photo":
        return (f'<label class="field">Podpis zdjęcia'
                f'<textarea name="name" rows="6" maxlength="{PHOTO_CAPTION_LIMIT}"{required_attr}>{h(value)}</textarea>'
                f'<small>Do {PHOTO_CAPTION_LIMIT} znaków.</small></label>')
    return field("Tytuł nagrania", "name", value,
                 extra=f'maxlength="{AUDIO_TITLE_LIMIT}"{required_attr}')


def btn(label, soft=False, extra=""):
    return f'<button type="submit" class="button{" button-soft" if soft else ""}" {extra}>{label}</button>'


def option(value, label, active=False):
    return f'<option value="{h(value)}"{" selected" if active else ""}>{h(label)}</option>'


def layout(title, body, key=None, section="", message=""):
    nav = ""
    if key:
        trips = ' aria-current="page"' if section == "trips" else ""
        atlas = ' aria-current="page"' if section == "atlas" else ""
        nav = f'''<nav aria-label="Studio"><a href="/studio/"{trips}>Wyprawy</a>
        <a href="/studio/atlas"{atlas}>Atlas Erti</a><a href="/studio/backup">Kopia bazy</a></nav>
        {form(key, "/studio/logout", btn("Wyloguj", True), "logout")}'''
    alert = f'<p class="form-alert" role="status">{h(message)}</p>' if message else ""
    return f'''<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(title)} · Erti Pocket Studio</title><link rel="icon" href="/public/icon-192.png">
<link rel="stylesheet" href="/public/leaflet.css"><link rel="stylesheet" href="/public/styles.css">
<script defer src="/public/leaflet.js"></script><script defer src="/public/studio.js"></script></head>
<body class="studio"><a class="skip" href="#main">Przejdź do treści</a><header class="topbar"><div class="wrap top-inner">
<a class="brand" href="/studio/"><span class="brand-mark">{MOUNTAIN}</span>
<span>Erti <em>Pocket</em><small>STUDIO AUTORSKIE</small></span></a>{nav}</div></header>
<main id="main" class="wrap studio-main">{alert}{body}</main></body></html>'''


def login(message=""):
    body = '''<section class="panel login-panel"><p class="eyebrow">Erti Pocket Studio</p>
    <h1>Panel autorski</h1><p>Zaloguj się, aby zarządzać wyprawami i Atlasem Erti.</p>
    <form method="post" action="/studio/login">
    <label class="field">Hasło Studio<input name="password" type="password" required autofocus autocomplete="current-password"></label>
    <button class="button" type="submit">Zaloguj</button></form></section>'''
    return layout("Zaloguj", body, message=message)


def header(label, title, copy, back=None):
    link = f'<a class="back" href="{back[0]}">← {back[1]}</a>' if back else ""
    return f'<header class="view-head">{link}<p class="eyebrow">{label}</p><h1>{h(title)}</h1><p>{copy}</p></header>'


def dashboard(db, key):
    rows = db.execute("""
        SELECT t.id,t.name,COUNT(d.id) AS days FROM trips t
        LEFT JOIN days d ON d.trip_id=t.id GROUP BY t.id ORDER BY t.id DESC
    """).fetchall()
    items = "".join(
        f'''<li><a href="/studio/trip/{row["id"]}"><strong>{h(row["name"])}</strong>
        <span>Liczba dni: {row["days"]} →</span></a></li>''' for row in rows
    )
    listing = f'<ul class="studio-list">{items}</ul>' if items else '<p>Utwórz pierwszą wyprawę.</p>'
    new = form(key, "/studio/trip/new",
               field("Nazwa wyprawy", "name", extra='required maxlength="100"') + btn("Utwórz wyprawę"))
    return layout("Wyprawy", header("Studio", "Wyprawy", "Twórz programy i udostępniaj uczestnikom osobny link do każdej wyprawy.") +
                  f'<div class="plan-grid"><section class="panel"><h2>Moje wyprawy</h2>{listing}</section>'
                  f'<section class="panel"><h2>Nowa wyprawa</h2>{new}</section></div>', key, "trips")


def trip_detail(db, trip, key):
    trip_id = trip["id"]
    root = f"/studio/trip/{trip_id}"
    url = f'/wyprawa/{trip["token"]}/'
    rename = form(key, root + "/rename",
                  field("Nazwa wyprawy", "name", trip["name"], extra='required maxlength="100"') + btn("Zapisz nazwę", True))
    new_day = form(key, root + "/day/new",
                   field("Nazwa dnia (opcjonalna)", "name", extra='maxlength="100"') + btn("Dodaj dzień"))
    days = days_for(db, trip_id)
    atlas = db.execute("SELECT id,name,category FROM places ORDER BY name,id").fetchall()
    program = "".join(day_detail(db, day, i, root, key, atlas, len(days)) for i, day in enumerate(days, 1))
    program = program or '<p>Dodaj pierwszy dzień programu.</p>'
    regenerate = form(key, root + "/renew", btn("Zmień link", True),
                      'confirm-link', False)
    body = header("Program wyprawy", trip["name"], "Ułóż dni i dodaj punkty z Atlasu Erti.", ("/studio/", "Wszystkie wyprawy"))
    body += f'''<div class="plan-grid"><section class="panel"><h2>Program</h2>{program}</section>
    <div><section class="panel"><h2>Link uczestnika</h2>
    <p>Udostępnij ten link uczestnikom. Każda osoba, która go zna, może otworzyć tę wyprawę.</p>
    <div class="studio-actions"><a class="button" href="{url}">Otwórz widok uczestnika</a>
    <button class="button button-soft" type="button" data-copy="{url}">Kopiuj link</button></div>
    <p class="copy-status" role="status"></p>{regenerate}</section>
    <section class="panel"><h2>Dodaj dzień</h2>{new_day}</section>
    <section class="panel"><h2>Ustawienia wyprawy</h2>{rename}</section></div></div>'''
    return layout(trip["name"], body, key, "trips")


def day_detail(db, day, number, trip_root, key, atlas, day_count):
    action = f'{trip_root}/day/{day["id"]}'
    members = members_for(db, day["id"])
    known = {item["id"] for item in members}
    entries = []
    for index, item in enumerate(members):
        row = action + f'/place/{item["id"]}'
        controls = [
            form(key, row + "/up", btn("↑", True, f'aria-label="Przesuń {h(item["name"])} w górę"{" disabled" if not index else ""}')),
            form(key, row + "/down", btn("↓", True, f'aria-label="Przesuń {h(item["name"])} w dół"{" disabled" if index == len(members)-1 else ""}')),
            form(key, row + "/remove", btn("Usuń", True, f'aria-label="Usuń {h(item["name"])} z dnia {number}"')),
        ]
        entries.append(f'<li><span>{TAGS[item["category"]][0]} {h(item["name"])}</span><div class="mini-actions">{"".join(controls)}</div></li>')
    listing = f'<ol class="studio-itinerary">{"".join(entries)}</ol>' if entries else '<p>Dodaj miejsce z Atlasu.</p>'
    candidates = "".join(option(item["id"], item["name"]) for item in atlas if item["id"] not in known)
    add = form(key, action + "/add",
               f'<label class="field">Miejsce w dniu {number}<select name="place" required>{option("", "Wybierz miejsce")}{candidates}</select></label>'
               + btn("Dodaj miejsce", True), "compact-form") if candidates else ""
    if not atlas:
        add = '<a href="/studio/atlas">Dodaj pierwsze miejsce do Atlasu Erti</a>'
    manage = (
        form(key, action + "/rename", field("Nazwa dnia", "name", day["name"], extra='maxlength="100"') + btn("Zapisz nazwę dnia", True), "compact-form")
        + '<div class="studio-actions">'
        + form(key, action + "/up", btn("Dzień w górę", True, 'disabled' if number == 1 else ''))
        + form(key, action + "/down", btn("Dzień w dół", True, 'disabled' if number == day_count else ''))
        + form(key, action + "/remove", btn("Usuń dzień", True), "confirm-day")
        + '</div>'
    )
    return f'''<section class="day"><h3>Dzień {number}{' · ' + h(day["name"]) if day["name"] else ''}</h3>
    {listing}{add}<details><summary>Ustawienia dnia {number}</summary>{manage}</details></section>'''


def geography(country, region, filtering=False):
    first_country = "Wszystkie kraje" if filtering else "Wybierz kraj"
    first_region = "Wszystkie regiony" if filtering else "Wybierz region"
    countries = option("", first_country) + "".join(option(code, name, country == code)
                                                    for code, (name, _) in REGIONS.items())
    regions = option("", first_region)
    for code, (name, names) in REGIONS.items():
        choices = "".join(option(value, value, region == value) for value in names)
        regions += f'<optgroup label="{h(name)}" data-country="{code}">{choices}</optgroup>'
    return f'''<div class="coords" data-geography>
    <label class="field">Kraj<select name="country">{countries}</select></label>
    <label class="field">Region<select name="region">{regions}</select></label></div>'''


def place_fields(place):
    def val(key):
        value = place[key] if place else None
        return "" if value is None else value

    categories = "".join(option(key, f"{icon} {label}", key == val("category") or not place and key == "other")
                         for key, (icon, label, _) in TAGS.items())
    geo = geography(val("country"), val("region"))
    return f'''{field("Nazwa miejsca", "name", val("name"), extra='required maxlength="120"')}
    {field("Nazwa gruzińska lub ormiańska", "local_name", val("local_name"), extra='maxlength="120"')}
    <label class="field">Kategoria pinezki<select name="category">{categories}</select></label>{geo}
    <fieldset class="atlas-location" data-location><legend>Położenie na mapie</legend>
      <label class="field">Miejscowość lub zabytek<input type="search" data-map-query placeholder="Np. Erywań albo Gergeti" maxlength="140"></label>
      <button class="button button-soft" type="button" data-map-search>Szukaj na mapie</button>
      <p class="map-legend" data-map-status role="status">Wyszukaj miejsce albo dotknij mapy, aby ustawić pinezkę.</p>
      <ul class="map-search-results" data-map-results></ul>
      <div class="atlas-map" data-atlas-map aria-label="Mapa ustawiania pinezki"></div>
      <div class="coords">{field("Szerokość geograficzna", "latitude", val("latitude"), "number", 'step="any" min="-90" max="90"')}
      {field("Długość geograficzna", "longitude", val("longitude"), "number", 'step="any" min="-180" max="180"')}</div>
    </fieldset>
    <div class="rich-editor" data-editor>
      <label for="place-description">Opis</label>
      <div class="editor-tools" role="group" aria-label="Formatowanie opisu">
        <button type="button" class="button button-soft" data-format="heading">Nagłówek</button>
        <button type="button" class="button button-soft" data-format="bold"><strong>Pogrubienie</strong></button>
        <button type="button" class="button button-soft" data-format="paragraph">Akapit</button>
        <button type="button" class="button button-soft" data-format="link">Link</button>
      </div>
      <textarea id="place-description" name="description" rows="6" maxlength="16000">{h(val("description"))}</textarea>
      <p class="map-legend">Zaznacz tekst i wybierz formatowanie. Linki obsługują adresy HTTPS i HTTP.</p>
    </div>
    <label class="field">Źródła historyczne (tylko dla autorki)<textarea name="historical_sources" rows="4" maxlength="16000">{h(val("historical_sources"))}</textarea></label>'''


def atlas_view(db, key, filters):
    query = filters.get("q", [""])[0][:120].strip()
    country = filters.get("country", [""])[0]
    region = filters.get("region", [""])[0]
    category = filters.get("category", [""])[0]
    needle = search_key(query)
    rows = db.execute("SELECT id,name,category,local_name,country,region FROM places ORDER BY name,id")
    shown = [item for item in rows if (not country or item["country"] == country)
             and (not region or item["region"] == region) and (not category or item["category"] == category)
             and all(part in search_key(" ".join((item["name"], item["local_name"], item["region"],
                         REGIONS.get(item["country"], ("",))[0], TAGS[item["category"]][1]))) for part in needle.split())]
    items = "".join(f'''<li><a href="/studio/place/{item["id"]}"><span class="atlas-place-name">
        <strong>{TAGS[item["category"]][0]} {h(item["name"])}</strong>
        <small>{h(" · ".join(filter(None, (item["local_name"], item["region"]))))}</small></span>
        <span>{TAGS[item["category"]][1]} →</span></a></li>''' for item in shown)
    listing = f'<ul class="studio-list">{items}</ul>' if items else '<p>Brak miejsc pasujących do wyszukiwania.</p>'
    categories = option("", "Wszystkie kategorie") + "".join(option(code, label, category == code)
                                                              for code, (_, label, _) in TAGS.items())
    search = f'''<form class="atlas-filters" action="/studio/atlas" method="get">
        {field("Szukaj w Atlasie", "q", query, "search", 'maxlength="120"')}
        {geography(country, region, filtering=True)}
        <label class="field">Kategoria<select name="category">{categories}</select></label>
        <div class="studio-actions">{btn("Filtruj")}<a href="/studio/atlas">Wyczyść filtry</a></div>
        </form><p class="map-legend">Liczba wyników: {len(shown)}</p>'''
    create = form(key, "/studio/place/new", place_fields(None) + initial_upload_fields() + btn("Dodaj miejsce"), upload=True)
    body = header("Baza miejsc", "Atlas Erti", "Zapisz miejsce raz i wykorzystaj je w dowolnej liczbie wypraw.")
    body += f'<div class="plan-grid atlas-grid"><section class="panel"><h2>Miejsca</h2>{search}{listing}</section><section class="panel"><h2>Nowe miejsce</h2>{create}</section></div>'
    return layout("Atlas Erti", body, key, "atlas")


def initial_upload_fields():
    return '''<fieldset class="atlas-location"><legend>Zdjęcia i nagrania (opcjonalnie)</legend>
    <label class="field">Zdjęcia<input type="file" name="photos" accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp" multiple></label>
    <label class="field">Nagrania<input type="file" name="recordings" accept=".mp3,.wav,.ogg,.m4a,.mp4,audio/*" multiple></label>
    <p class="map-legend">Do 40 MB na plik i 160 MB łącznie. Tytuły i teksty alternatywne możesz edytować po zapisaniu.</p></fieldset>'''


def backup_view(key):
    body = header("Archiwum Studio", "Kopia bazy", "Pobierz lub odtwórz miejsca, wyprawy, opisy, źródła i pliki multimedialne.")
    body += f'''<div class="plan-grid"><section class="panel"><h2>Eksport</h2>
    <p>Plik ZIP zawiera również źródła autorskie i linki uczestników. Przechowuj go prywatnie.</p>
    <a class="button" href="/studio/backup/export">Pobierz kopię ZIP</a></section>
    <section class="panel"><h2>Import kopii</h2>
    <p>Odtworzenie kopii zastąpi obecną bazę. Przed importem pobierz aktualną kopię ZIP.</p>
    <form data-restore>{csrf(key)}
      <label class="field">Kopia ZIP<input type="file" name="backup" accept=".zip,application/zip" required></label>
      <label class="backup-confirm"><input type="checkbox" required> Potwierdzam zastąpienie obecnej bazy</label>
      <div class="actions">{btn("Odtwórz bazę")}</div>
      <p class="map-legend" role="status" data-restore-status></p>
    </form></section></div>'''
    return layout("Kopia bazy", body, key)


def place_detail(db, place, key):
    root = f'/studio/place/{place["id"]}'
    modify = form(key, root, place_fields(place) + btn("Zapisz zmiany"))
    items = []
    for media in media_for(db, place["id"]):
        url = f'{root}/media/{media["id"]}'
        image = f'<img src="{url}" alt="">' if media["kind"] == "photo" else f'<audio controls preload="none" src="{url}"></audio>'
        save_label = "Zapisz podpis" if media["kind"] == "photo" else "Zapisz nazwę"
        rename = form(key, url + "/rename", media_name_field(media["kind"], media["name"], required=True) + btn(save_label, True))
        replace = file_form(key, url + "/replace", media["kind"], "Zastąp plik", named=False)
        remove = form(key, url + "/remove", btn("Usuń plik", True), "confirm-media")
        items.append(f'<article class="asset-row">{image}{rename}{replace}{remove}</article>')
    uploads = file_form(key, root + "/photo", "photo", "Dodaj zdjęcie", multiple=True)
    uploads += file_form(key, root + "/audio", "audio", "Dodaj nagranie", multiple=True)
    body = header("Atlas Erti", place["name"], "Zmiany pojawią się w każdej wyprawie, do której przypisano to miejsce.", ("/studio/atlas", "Atlas Erti"))
    body += f'''<div class="detail-grid"><section class="panel"><h2>Dane miejsca</h2>{modify}</section>
    <div><section class="panel"><h2>Dodaj materiały</h2>{uploads}</section>
    <section class="panel"><h2>Zdjęcia i nagrania</h2>{"".join(items) or "<p>Brak plików.</p>"}</section></div></div>'''
    return layout(place["name"], body, key, "atlas")


def file_form(key, action, kind, button, named=True, multiple=False):
    types = '.jpg,.jpeg,.png,.webp' if kind == "photo" else '.mp3,.wav,.ogg,.m4a,.mp4,audio/*'
    title = "Zdjęcie (JPG, PNG, WebP)" if kind == "photo" else "Nagranie (MP3, WAV, OGG, M4A)"
    name = media_name_field(kind) if named else ""
    if multiple:
        name += '<p class="map-legend">Przy wielu plikach podpisy lub tytuły będą pochodziły z nazw plików; zmienisz je osobno po dodaniu.</p>'
    return form(key, action, f'<label class="field">{title}<input type="file" name="media" accept="{types}" {"multiple" if multiple else ""} required></label>'
                + name + btn(button, True), "upload-form", upload=True)
