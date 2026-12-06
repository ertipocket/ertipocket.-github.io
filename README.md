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

## Praca z Atlasem

- Wybierz kraj i region. Pole nazwy lokalnej przyjmuje alfabet gruziński i ormiański. Wyszukiwanie w bazie uwzględnia nazwę główną, lokalną, kraj, region i kategorię; można łączyć je z filtrami.
- Wpisz nazwę miejscowości albo zabytku i wybierz **Szukaj na mapie**. Wybranie wyniku lub dotknięcie mapy uzupełnia współrzędne. Nadal można je wpisać ręcznie. Wyszukiwanie korzysta z [Photon i danych OpenStreetMap](https://github.com/komoot/photon/blob/master/README.md), działa po naciśnięciu przycisku i zapisuje wyniki na siedem dni. Adres zgodnej usługi można zmienić przez `ERTI_PHOTON_URL`.
- Pasek edytora dodaje nagłówki, pogrubienie, akapity i linki. Obsługiwane są też znaczniki wpisywane ręcznie: `## Nagłówek`, `**tekst**` i `[etykieta](https://adres)`. Akapity rozdziela pusty wiersz. Pole **Źródła historyczne** jest dostępne w Studio i w prywatnej kopii bazy.
- Można wybrać kilka zdjęć lub nagrań z telefonu w jednym kroku. Po zapisie można zmienić tytuł lub tekst alternatywny każdego pliku. Limit wynosi 40 MB na plik i 160 MB na formularz.

## Kopie zapasowe

W Studio otwórz **Kopia bazy**. Eksport ZIP obejmuje Atlas, wyprawy, kolejne dni, przypisania, źródła i wszystkie zdjęcia oraz nagrania. Linki uczestników zapisane w kopii zostają odtworzone. Hasło Studio i sesje nie są częścią pliku. Zachowuj ZIP w prywatnym miejscu, bo zawiera materiały i linki dostępu.

Import zastępuje bazę po potwierdzeniu. Nieprawidłowe archiwum zostaje odrzucone przed zapisem. Rozmiar przesyłanej i rozpakowanej kopii można dostosować przez `ERTI_BACKUP_MAX_BYTES` (domyślnie 2 GiB).

## Propozycja bezpłatnego hostingu

**Oracle Cloud Always Free, Ubuntu, Caddy i SQLite na osobnym dysku blokowym.** Jedna maszyna Arm Ampere A1 z 1 OCPU i 6 GB RAM wystarcza do wdrożenia tego prototypu. Przy tworzeniu wybierz oznaczenie **Always Free** w regionie macierzystym. Dysk startowy i osobny dysk danych wliczają się do wspólnego limitu 200 GB. Na dysku danych zamontowanym jako `/srv/erti-data` umieść SQLite i materiały. SQLite jest częścią Pythona i nie wymaga osobnego dostawcy bazy.

1. Skopiuj pliki aplikacji na maszynę, np. do `/opt/erti-pocket`. Uruchom ją jako użytkownik bez uprawnień administratora przez usługę systemd z automatycznym restartem. Polecenie usługi: `python3 /opt/erti-pocket/server.py --host 127.0.0.1 --port 3000 --state-dir /srv/erti-data --secure-cookie`.
2. Skieruj nazwę DNS na serwer. Może to być istniejąca domena lub darmowa subdomena z [Duck DNS](https://www.duckdns.org/). Otwórz porty 80 i 443 i ustaw Caddy jako reverse proxy do `127.0.0.1:3000`. [Automatyczny HTTPS w Caddy](https://caddyserver.com/docs/automatic-https).
3. Regularnie pobieraj prywatny plik ZIP na własne urządzenie. Dysk zachowuje dane po restarcie i ponownym wdrożeniu aplikacji. Kopia poza Oracle pozwala odtworzyć bazę, jeśli instancja lub konto zostaną wygaszone.

Mogą wystąpić braki darmowej pojemności w regionie. Oracle może odzyskać nieaktywną instancję, więc plan nie gwarantuje ciągłej dostępności. Pozostań przy zasobach Always Free i nie przechodź na płatny plan. Oracle może wymagać karty do weryfikacji konta. [Zasoby Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) · [FAQ Oracle](https://www.oracle.com/cloud/free/faq/).
