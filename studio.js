document.addEventListener('click', async event => {
  const button = event.target.closest('[data-copy]');
  if (!button) return;
  const url = new URL(button.dataset.copy, location.href).href;
  const status = document.querySelector('.copy-status');
  try {
    await navigator.clipboard.writeText(url);
    status.textContent = 'Skopiowano link uczestnika.';
  } catch {
    status.textContent = url;
  }
});

document.addEventListener('submit', event => {
  const messages = {
    'confirm-link': 'Zmienić link uczestnika? Poprzedni link przestanie działać online.',
    'confirm-day': 'Usunąć ten dzień razem z przypisaniami miejsc?',
    'confirm-media': 'Usunąć ten plik ze wszystkich przypisanych wypraw?',
  };
  const entry = Object.keys(messages).find(key => event.target.classList.contains(key));
  if (entry && !window.confirm(messages[entry])) event.preventDefault();
});

for (const group of document.querySelectorAll('[data-geography]')) {
  const country = group.querySelector('[name="country"]');
  const region = group.querySelector('[name="region"]');
  function filterRegions() {
    for (const options of region.querySelectorAll('optgroup')) {
      options.hidden = Boolean(country.value && options.dataset.country !== country.value);
      options.disabled = options.hidden;
    }
    if (region.selectedOptions[0]?.parentElement.disabled) region.value = '';
  }
  country.addEventListener('change', filterRegions);
  filterRegions();
}

for (const editor of document.querySelectorAll('[data-editor]')) {
  const area = editor.querySelector('textarea');
  editor.addEventListener('click', event => {
    const format = event.target.closest('[data-format]')?.dataset.format;
    if (!format) return;
    const start = area.selectionStart;
    const end = area.selectionEnd;
    const selected = area.value.slice(start, end);
    const breakBefore = start > 0 && !area.value.slice(0, start).endsWith('\n') ? '\n\n' : '';
    let replacement;
    if (format === 'heading') replacement = `${breakBefore}## ${selected || 'Nagłówek'}\n\n`;
    if (format === 'bold') replacement = `**${selected || 'Tekst'}**`;
    if (format === 'paragraph') replacement = `${breakBefore || '\n\n'}${selected}`;
    if (format === 'link') {
      const url = window.prompt('Adres linku (HTTPS lub HTTP)');
      if (!url) return;
      try {
        const parsed = new URL(url);
        if (!['https:', 'http:'].includes(parsed.protocol) || parsed.username || parsed.password) throw new Error();
        replacement = `[${selected || 'Nazwa linku'}](${parsed.href.replaceAll('(', '%28').replaceAll(')', '%29')})`;
      } catch {
        window.alert('Wpisz prawidłowy adres HTTPS lub HTTP.');
        area.focus();
        return;
      }
    }
    if (area.value.length - (end - start) + replacement.length > area.maxLength) return;
    area.setRangeText(replacement, start, end, 'end');
    area.focus();
  });
}

const locationEditor = document.querySelector('[data-location]');
if (locationEditor) {
  const form = locationEditor.closest('form');
  const mapElement = locationEditor.querySelector('[data-atlas-map]');
  const lat = form.elements.latitude;
  const lng = form.elements.longitude;
  const query = locationEditor.querySelector('[data-map-query]');
  const search = locationEditor.querySelector('[data-map-search]');
  const results = locationEditor.querySelector('[data-map-results]');
  const status = locationEditor.querySelector('[data-map-status]');
  let map;
  let marker;

  function setPin(latitude, longitude, zoom = false) {
    lat.value = Number(latitude).toFixed(6);
    lng.value = Number(longitude).toFixed(6);
    if (map) {
      const point = [Number(lat.value), Number(lng.value)];
      if (marker) marker.setLatLng(point);
      else {
        const pin = L.divIcon({ className: 'erti-marker', iconSize: [42, 48], iconAnchor: [21, 46],
          html: '<span class="pin-shape" style="--pin-color:#285845"><span>📍</span></span>' });
        marker = L.marker(point, { icon: pin, keyboard: false }).addTo(map);
      }
      if (zoom) map.setView(point, 14);
    }
    status.textContent = 'Współrzędne pinezki zostały uzupełnione.';
  }

  if (window.L) {
    map = L.map(mapElement, { scrollWheelZoom: false, maxZoom: 19 }).setView([41.7, 44.6], 6);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, keepBuffer: 1,
      attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
    map.on('click', ({ latlng }) => setPin(latlng.lat, latlng.lng));
    function useFields(zoom = false) {
      if (lat.value && lng.value && lat.validity.valid && lng.validity.valid) setPin(lat.value, lng.value, zoom);
      else if (marker) {
        marker.remove();
        marker = undefined;
      }
    }
    for (const input of [lat, lng]) input.addEventListener('change', () => useFields());
    useFields(true);
  }

  async function searchMap() {
    if (search.disabled) return;
    const value = query.value.trim();
    if (value.length < 2) {
      status.textContent = 'Wpisz co najmniej dwa znaki.';
      query.focus();
      return;
    }
    results.replaceChildren();
    status.textContent = 'Szukam na mapie…';
    search.disabled = true;
    try {
      const params = new URLSearchParams({ q: value, country: form.elements.country.value });
      const response = await fetch('/studio/geocode?' + params);
      const points = await response.json();
      if (!response.ok) throw new Error(points.error || 'Wyszukiwarka jest chwilowo niedostępna.');
      status.textContent = points.length ? 'Wybierz wynik, aby ustawić pinezkę.' : 'Brak wyników. Spróbuj innej nazwy.';
      for (const point of points) {
        const item = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'button button-soft';
        button.textContent = point.label;
        button.addEventListener('click', () => {
          setPin(point.latitude, point.longitude, true);
          results.replaceChildren();
          lat.focus({ preventScroll: true });
        });
        item.append(button);
        results.append(item);
      }
    } catch (error) {
      status.textContent = error instanceof SyntaxError
        ? 'Wyszukiwanie jest chwilowo niedostępne. Ustaw pinezkę ręcznie.' : error.message;
    } finally {
      search.disabled = false;
    }
  }

  search.addEventListener('click', searchMap);
  query.addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.isComposing) {
      event.preventDefault();
      searchMap();
    }
  });
}

const restore = document.querySelector('[data-restore]');
if (restore) restore.addEventListener('submit', async event => {
  event.preventDefault();
  const file = restore.elements.backup.files[0];
  const status = restore.querySelector('[data-restore-status]');
  const submit = restore.querySelector('button');
  if (!file || submit.disabled) return;
  submit.disabled = true;
  status.textContent = 'Wczytuję i sprawdzam kopię…';
  try {
    const response = await fetch('/studio/backup/import', {
      method: 'POST', body: file,
      headers: { 'X-Erti-CSRF': restore.elements.csrf.value, 'X-Erti-Restore': 'replace' },
    });
    if (response.status === 401) throw new Error('Zaloguj się ponownie w Studio.');
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.error || 'Nie udało się odtworzyć kopii.');
    restore.reset();
    status.textContent = 'Odtworzono bazę wraz z materiałami.';
  } catch (error) {
    status.textContent = error instanceof SyntaxError ? 'Przesyłanie kopii nie powiodło się.' : error.message;
  } finally {
    submit.disabled = false;
  }
});
