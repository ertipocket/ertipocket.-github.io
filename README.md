# Erti Pocket i Erti Pocket Studio

Polskojęzyczny przewodnik po Gruzji w formie PWA oraz panel autorski. Autor zarządza wspólnym Atlasem Erti, tworzy wyprawy i układa osobny program dzień po dniu. Zdjęcia i własne nagrania dodaje się do miejsca raz. Każda wyprawa, do której to miejsce przypisano, korzysta z jego aktualnej karty.

## Uruchomienie

Aplikacja wymaga Python 3.10+ i korzysta z biblioteki standardowej oraz SQLite. Nie wymaga konta w zewnętrznej usłudze.

```sh
python3 server.py --demo
```

- **Studio** [http://localhost:3000/studio/](http://localhost:3000/studio/). Wygenerowane hasło zostaje zapisane w `.erti-state/studio-password.txt`. W ustawionym środowisku można zamiast tego przekazać `ERTI_STUDIO_PASSWORD` z co najmniej 16 znakami.
- **Demo dla uczestnika** [http://localhost:3000/demo/](http://localhost:3000/demo/). Działa podczas uruchomienia z `--demo`. Przykładowe karty zawierają nazwy, lokalizacje i otwarte zdjęcia. Pola opisów są puste.
- **Własne dane.** Uruchom Studio bez `--demo` z osobnym `--state-dir`. Ten katalog zawiera bazę i wszystkie przesłane pliki. Przechowuj go poza repozytorium i uwzględnij w kopii zapasowej. Przy dostępie zdalnym użyj HTTPS oraz `--secure-cookie`. Domyślnie serwer nasłuchuje tylko na adresie lokalnym.

W Atlasie dodaj własny opis oraz zdjęcia (JPG, PNG, WebP) i nagrania (MP3, WAV, OGG, M4A). Maksymalny rozmiar pojedynczego pliku wynosi 40 MB. Dodaj dni w widoku wyprawy i przypisz miejsca z Atlasu. Do programu możesz dodać to samo miejsce w różnych dniach.

## Dostęp uczestników i tryb offline

Studio weryfikuje hasło na serwerze i chroni sesję oraz formularze. Atlas, dane autorskie i pliki źródłowe nie są częścią publicznej aplikacji. Każda wyprawa ma odrębny, losowy link dostępu. Każdy, komu przekazano link, może go użyć do otwarcia tej wyprawy. Serwer sprawdza przypisanie również przy bezpośrednim pobraniu zdjęcia lub nagrania.

Na stronie wyprawy wybierz **Zapisz offline → Zapisz materiały** jeszcze przed utratą połączenia. Pobrana kopia zawiera program, opisy, zdjęcia i nagrania. Po zmianach użyj **Zaktualizuj materiały**. Zmiana linku odcina dostęp do poprzedniego adresu online. Nie usuwa kopii zapisanej wcześniej na urządzeniu uczestnika.

Mapa pobiera kafelki OpenStreetMap na bieżąco, pokazuje wyłącznie pinezki miejsc z programu i otwiera ich karty. Naciśnięcie punktu na liście działa również offline.

## GitHub Pages

Workflow **Publiczne demo Erti Pocket** buduje wyłącznie statyczną próbkę z publicznymi zdjęciami i pustymi opisami. Eksport tworzy nową bazę tymczasową z danymi demonstracyjnymi. Nie korzysta z bazy Studio, haseł ani przesłanych plików. W ustawieniach repozytorium wybierz **Settings → Pages → Source → GitHub Actions**. Sama usługa Pages nie uruchamia serwera Studio ani chronionych linków uczestnika.

Aby sprawdzić statyczny eksport lokalnie, uruchom `python3 export_demo.py dist`, a potem `python3 -m http.server 3000 --directory dist`. Katalog docelowy musi być pusty.

## Testy

`npm install --no-save playwright && npx playwright install chromium && node tests/smoke.cjs`. Możesz wskazać systemowe Chromium przez `CHROMIUM`. Test korzysta z osobnej tymczasowej bazy i syntetycznego tonu testowego w pliku WAV. Nie dołącza żadnego nagrania do demo.

## Źródła

- Mapę wyświetla [Leaflet 1.9.4 (BSD-2-Clause)](vendor/LEAFLET-LICENSE). Kafelki i dane: [© OpenStreetMap](https://www.openstreetmap.org/copyright).
- Okładka Gergeti, Vyacheslav Argenberg, [zdjęcie źródłowe](https://commons.wikimedia.org/wiki/File:Gergeti_Trinity_Church,_Mountain_pasture,_Georgia.jpg), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Tbilisi, Giorgi Balakhadze, [zdjęcie źródłowe](https://commons.wikimedia.org/wiki/File:Old_Tbilisi_from_Metekhi,_Georgia.jpg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
- Kazbegi, Vyacheslav Argenberg, [zdjęcie źródłowe](https://commons.wikimedia.org/wiki/File:Gergeti_Trinity_Church_and_Kuru_mountain_range_as_seen_from_Kazbek_slopes,_Georgia.jpg), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Kachetia, Bernard Gagnon, [zdjęcie źródłowe](https://commons.wikimedia.org/wiki/File:View_of_Sighnaghi_01.jpg), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Zdjęcia zmniejszono i wykadrowano.
