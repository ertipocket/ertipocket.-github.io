const paths = {
  mountain: '<path d="m2 19 6-10 3 4 4-8 7 14H2Z"/><path d="m12 11 3 2 2-1"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
  map: '<path d="M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3zM9 3v15M15 6v15"/>',
  pin: '<path d="M19 10c0 5-7 10-7 10S5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>',
  audio: '<path d="M3 14v-2a9 9 0 0 1 18 0v2M3 14a2 2 0 0 1 2-2h1a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zm13 0a2 2 0 0 1 2-2h1a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2z"/>',
};

const main = document.querySelector('main');
const dialog = document.querySelector('#modal');
const modalTitle = document.querySelector('#modal-title');
const modalContent = document.querySelector('#modal-content');
const label = document.querySelector('#offline-label');
const icon = name => `<span data-icon="${name}"></span>`;
const escape = value => String(value).replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char]);

let guide;
let map;
let saved = false;
let storing = false;
let storageNote = '';
let installPrompt;
let worker;

function fillIcons(node) {
  node.querySelectorAll('[data-icon]:empty').forEach(element => {
    element.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
      stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[element.dataset.icon]}</svg>`;
  });
}

function openDialog(kind, title, markup) {
  dialog.dataset.kind = kind;
  modalTitle.textContent = title;
  modalContent.innerHTML = markup;
  fillIcons(modalContent);
  if (!dialog.open) dialog.showModal();
}

function placeList(place) {
  return `<button class="place-link" type="button" data-place="${place.id}">
    <span class="place-symbol" aria-hidden="true">${escape(place.icon)}</span>
    <span><strong>${escape(place.name)}</strong><small>${escape(place.label)}</small></span>
    ${icon('arrow')}</button>`;
}

function program() {
  const count = guide.days.length;
  const dayList = guide.days.map(({ name, places }, index) => `<section class="panel program-day">
    <h3><span>Dzień ${index + 1}</span>${name ? escape(name) : 'Program dnia'}</h3>
    ${places.length ? `<ol>${places.map(id => `<li>${placeList(guide.places[id])}</li>`).join('')}</ol>` : '<p>Brak przypisanych miejsc.</p>'}
  </section>`).join('');
  return `<section class="hero guide-hero" aria-labelledby="hero-title">
    <div class="hero-content">
      <p class="eyebrow">Twoja wyprawa po Gruzji</p>
      <h1 id="hero-title">${escape(guide.name)}</h1>
      <p class="hero-copy">Przeglądaj program dzień po dniu i otwieraj karty miejsc z Twojej wyprawy.</p>
      <a class="button button-gold" href="#mapa">${icon('map')} Otwórz mapę</a>
    </div>
    <span class="hero-caption">${icon('pin')} Gergeti, Wielki Kaukaz</span>
  </section>
  <section aria-labelledby="program-title">
    <div class="section-head"><div><p class="eyebrow">Dzień po dniu</p><h2 id="program-title">Program wyprawy</h2></div>
    <p>Liczba dni: ${count}</p></div>
    <div class="program-grid">${dayList || '<p class="panel">Program tej wyprawy jest w przygotowaniu.</p>'}</div>
  </section>`;
}

function mapView() {
  const points = Object.values(guide.places);
  const mapped = points.filter(place => place.latitude !== null && place.longitude !== null);
  const message = mapped.length ? 'Mapa OpenStreetMap wymaga połączenia z internetem. Listę miejsc możesz przeglądać offline.'
    : 'Żadne miejsce z tej wyprawy nie ma jeszcze współrzędnych.';
  return `<header class="view-head"><p class="eyebrow">Twoja wyprawa</p><h1>Mapa miejsc</h1>
    <p>Kliknij pinezkę, aby otworzyć kartę miejsca.</p></header>
    <div class="map-grid">
      <div><div class="interactive-map" id="map" aria-label="Mapa miejsc przypisanych do wyprawy"></div>
      <p id="map-status" class="map-legend" role="status">${message}</p></div>
      <section class="panel"><h2>Miejsca wyprawy</h2>
      ${points.length ? `<ul class="map-place-list">${points.map(place => `<li>${placeList(place)}</li>`).join('')}</ul>` : '<p>Brak przypisanych miejsc.</p>'}</section>
    </div>`;
}

function setupMap() {
  const points = Object.values(guide.places).filter(place => place.latitude !== null && place.longitude !== null);
  if (!navigator.onLine || !window.L) {
    document.querySelector('#map').innerHTML = '<p>Mapa OpenStreetMap jest dostępna online. Karty miejsc znajdziesz na liście.</p>';
    return;
  }
  map = L.map('map', { scrollWheelZoom: false, maxZoom: 19 }).setView([41.9, 44.1], 7);
  const layer = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    keepBuffer: 1,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);
  layer.on('tileerror', () => {
    const status = document.querySelector('#map-status');
    if (status) status.textContent = 'Część kafelków mapy jest niedostępna. Karty miejsc nadal możesz otworzyć z listy.';
  });
  const bounds = [];
  for (const point of points) {
    const anchor = [point.latitude, point.longitude];
    bounds.push(anchor);
    const color = /^#[0-9a-f]{6}$/i.test(point.color) ? point.color : '#317366';
    const marker = L.marker(anchor, {
      icon: L.divIcon({
        className: 'erti-marker',
        html: `<span class="pin-shape" style="--pin-color:${color}"><span>${escape(point.icon)}</span></span>`,
        iconSize: [42, 48], iconAnchor: [21, 46],
      }),
      title: point.name,
      alt: point.name,
    }).addTo(map);
    marker.getElement().setAttribute('aria-label', point.name);
    marker.on('click', () => showPlace(point.id));
  }
  if (bounds.length) map.fitBounds(bounds, { maxZoom: 13, padding: [45, 50] });
}

function showPlace(id) {
  const place = guide.places[id];
  if (!place) return;
  const photos = place.media.filter(item => item.kind === 'photo');
  const audio = place.media.filter(item => item.kind === 'audio');
  const markup = photos.map(item => `<figure class="place-photo">
    <img src="${escape(item.path)}" alt="${escape(item.name)}">
    <figcaption>${item.name ? `<span class="photo-caption">${escape(item.name)}</span>` : ''}
    ${item.credit ? `<a href="${escape(item.credit[1])}">${escape(item.credit[0])}</a> ·
    <a href="${escape(item.credit[2])}">licencja</a>` : ''}</figcaption>
  </figure>`).join('');
  openDialog('place', place.name, `<p class="place-category">${escape(place.icon)} ${escape(place.label)}</p>
    ${place.local_name ? `<p class="local-name" lang="${place.country === 'Armenia' ? 'hy' : 'ka'}">${escape(place.local_name)}</p>` : ''}
    ${place.country || place.region ? `<p class="map-legend">${[place.country, place.region].filter(Boolean).map(escape).join(' · ')}</p>` : ''}
    ${markup}${place.description_html ? `<div class="rich-description">${place.description_html}</div>`
      : place.description ? `<p class="place-description">${escape(place.description)}</p>` : ''}
    ${audio.map(item => `<section class="place-audio"><h3>${icon('audio')} ${escape(item.name)}</h3>
      <audio controls preload="metadata" src="${escape(item.path)}" aria-label="${escape(item.name)}"></audio></section>`).join('')}
    ${!place.description && !place.media.length ? '<p>Karta jest w przygotowaniu.</p>' : ''}
  `);
}

function render(focus = false) {
  if (!guide) return;
  if (map) {
    map.remove();
    map = undefined;
  }
  const route = location.hash === '#mapa' ? 'mapa' : 'program';
  document.querySelectorAll('nav a').forEach(link => {
    if (link.hash === `#${route}`) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  main.innerHTML = route === 'mapa' ? mapView() : program();
  fillIcons(main);
  if (route === 'mapa') setupMap();
  if (focus) {
    window.scrollTo(0, 0);
    main.focus({ preventScroll: true });
  }
}

function showOffline() {
  const status = storageNote || (saved ? 'Program i materiały tej wyprawy są zapisane na tym urządzeniu.'
    : 'Przy połączeniu z internetem zapisz dni, opisy, zdjęcia i nagrania tej wyprawy.');
  openDialog('offline', 'Materiały offline', `<p role="status">${escape(status)}</p>
    <p>Mapa OpenStreetMap potrzebuje internetu. Zapis dotyczy tej wyprawy i tej przeglądarki.</p>
    <div class="actions">
      <button class="button" type="button" data-command="save" ${storing || !guide || !navigator.onLine || !worker ? 'disabled' : ''}>
        ${icon('download')} ${storing ? 'Zapisuję…' : saved ? 'Zaktualizuj materiały' : 'Zapisz materiały'}
      </button>
      ${installPrompt ? '<button class="button button-soft" type="button" data-command="install">Zainstaluj aplikację</button>' : ''}
    </div>`);
}

function workerMessage(action, timeout = 10000) {
  return new Promise((resolve, reject) => {
    const channel = new MessageChannel();
    const timer = setTimeout(() => {
      channel.port1.close();
      reject(new Error('Brak odpowiedzi przeglądarki.'));
    }, timeout);
    channel.port1.onmessage = ({ data }) => {
      clearTimeout(timer);
      channel.port1.close();
      resolve(data);
    };
    worker.postMessage(action, [channel.port2]);
  });
}

function updateStatus() {
  label.textContent = saved ? 'Gotowe offline' : 'Zapisz offline';
  if (dialog.open && dialog.dataset.kind === 'offline') showOffline();
}

async function setupWorker() {
  if (!('serviceWorker' in navigator)) return;
  try {
    await navigator.serviceWorker.register('./sw.js');
    worker = (await navigator.serviceWorker.ready).active;
    saved = Boolean(await workerMessage('status'));
    updateStatus();
  } catch {
    storageNote = 'Ta przeglądarka nie udostępnia zapisu offline.';
    updateStatus();
  }
}

async function saveOffline() {
  if (!worker || storing) return;
  storing = true;
  storageNote = 'Pobieram program i pliki…';
  showOffline();
  try {
    const result = await workerMessage('save', 180000);
    if (!result?.guide) throw new Error();
    guide = result.guide;
    saved = true;
    storageNote = 'Materiały tej wyprawy są gotowe offline.';
    render();
  } catch {
    storageNote = saved
      ? 'Aktualizacja się nie udała. Poprzedni zapis offline jest nadal dostępny.'
      : 'Zapis się nie udał. Sprawdź połączenie i wolne miejsce, a potem spróbuj ponownie.';
  }
  storing = false;
  updateStatus();
}

document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.dataset.place) showPlace(button.dataset.place);
  if (button.dataset.command === 'save') saveOffline();
  if (button.dataset.command === 'install') {
    installPrompt?.prompt();
    installPrompt = undefined;
    showOffline();
  }
});
document.querySelector('#offline-button').addEventListener('click', showOffline);
dialog.querySelector('.close-dialog').addEventListener('click', () => dialog.close());
dialog.addEventListener('close', () => { modalContent.replaceChildren(); });
window.addEventListener('hashchange', () => render(true));
for (const state of ['online', 'offline']) {
  window.addEventListener(state, () => {
    if (location.hash === '#mapa') render();
    updateStatus();
  });
}
window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault();
  installPrompt = event;
  updateStatus();
});

fillIcons(document);
setupWorker();
fetch('./guide.json').then(response => {
  if (!response.ok) throw new Error();
  return response.json();
}).then(data => {
  guide = data;
  document.title = `Erti Pocket — ${guide.name}`;
  render();
  updateStatus();
}).catch(() => {
  main.innerHTML = '<section class="panel loading"><h1>Program jest niedostępny</h1><p>Sprawdź połączenie albo poproś autorkę o aktualny link do wyprawy.</p></section>';
});
