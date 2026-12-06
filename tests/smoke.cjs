const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { mkdtemp, readFile, rm } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { chromium, devices } = require('playwright');

const password = 'erti-test-password-only';
const root = join(__dirname, '..');

function wavFixture() {
  const count = 8000;
  const bytes = Buffer.alloc(44 + count * 2);
  bytes.write('RIFF', 0);
  bytes.writeUInt32LE(bytes.length - 8, 4);
  bytes.write('WAVEfmt ', 8);
  bytes.writeUInt32LE(16, 16);
  bytes.writeUInt16LE(1, 20);
  bytes.writeUInt16LE(1, 22);
  bytes.writeUInt32LE(count, 24);
  bytes.writeUInt32LE(count * 2, 28);
  bytes.writeUInt16LE(2, 32);
  bytes.writeUInt16LE(16, 34);
  bytes.write('data', 36);
  bytes.writeUInt32LE(count * 2, 40);
  for (let index = 0; index < count; index++) bytes.writeInt16LE(Math.round(1000 * Math.sin(index / 4)), 44 + index * 2);
  return { name: 'dzwiek-testowy.wav', mimeType: 'audio/wav', buffer: bytes };
}

function launchServer(dir) {
  const server = spawn('python3', ['server.py', '--port', '0', '--state-dir', dir, '--demo'], {
    cwd: root, env: { ...process.env, ERTI_STUDIO_PASSWORD: password },
  });
  const origin = new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('Serwer nie uruchomił się.')), 8000);
    server.on('exit', code => {
      clearTimeout(timeout);
      reject(new Error(`Proces serwera zakończył się z kodem ${code}.`));
    });
    server.on('error', reject);
    server.stderr.on('data', data => process.stderr.write(data));
    server.stdout.on('data', data => {
      const match = /porcie (\d+)/.exec(String(data));
      if (match) {
        clearTimeout(timeout);
        resolve(`http://127.0.0.1:${match[1]}`);
      }
    });
  });
  return { server, origin };
}

async function makeTrip(page, name) {
  await page.getByRole('link', { name: 'Wyprawy', exact: true }).click();
  await page.getByLabel('Nazwa wyprawy').fill(name);
  await page.getByRole('button', { name: 'Utwórz wyprawę' }).click();
  await page.getByRole('heading', { name }).waitFor();
}

(async () => {
  const dir = await mkdtemp(join(tmpdir(), 'erti-test-'));
  const { server, origin } = launchServer(dir);
  let browser;
  try {
    const base = await origin;
    browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
    const author = await browser.newContext({ viewport: { width: 1440, height: 980 } });
    const studio = await author.newPage();
    studio.setDefaultTimeout(10000);

    assert.equal((await author.request.get(base + '/studio/atlas')).status(), 401);
    assert.equal((await author.request.post(base + '/studio/trip/new', { form: { name: 'Zabronione' } })).status(), 401);
    for (const resource of ['/server.py', '/.erti-state/studio-password.txt', '/studio_store.py']) {
      assert.equal((await author.request.get(base + resource)).status(), 404);
    }
    await studio.goto(base + '/studio/');
    await studio.getByLabel('Hasło Studio').fill('błędne-hasło');
    await studio.getByRole('button', { name: 'Zaloguj' }).click();
    await studio.getByText('Nieprawidłowe hasło.').waitFor();
    await studio.getByLabel('Hasło Studio').fill(password);
    await studio.getByRole('button', { name: 'Zaloguj' }).click();
    await studio.getByRole('heading', { name: 'Moje wyprawy' }).waitFor();
    assert.equal((await author.request.post(base + '/studio/trip/new', { form: { name: 'Brak CSRF' } })).status(), 403);

    await studio.getByRole('link', { name: 'Atlas Erti', exact: true }).click();
    await studio.getByLabel('Nazwa miejsca').fill('Punkt testowy');
    await studio.getByLabel('Kategoria pinezki').selectOption('cave');
    await studio.getByLabel('Szerokość geograficzna').fill('41.72');
    await studio.getByLabel('Długość geograficzna').fill('44.78');
    await studio.getByLabel('Opis', { exact: true }).fill('Pierwsza wersja testowa.');
    await studio.getByRole('button', { name: 'Dodaj miejsce' }).click();
    await studio.getByRole('heading', { name: 'Punkt testowy' }).waitFor();
    await studio.getByLabel('Opis', { exact: true }).fill('Zmieniony opis testowy <b>jako tekst</b>.');
    await studio.getByRole('button', { name: 'Zapisz zmiany' }).click();
    const photo = await readFile(join(root, 'assets', 'icon-192.png'));
    await studio.getByLabel('Zdjęcie (JPG, PNG, WebP)').setInputFiles({
      name: 'test.png', mimeType: 'image/png', buffer: photo,
    });
    await studio.getByLabel('Tekst alternatywny zdjęcia').fill('Zdjęcie testowe');
    await studio.getByRole('button', { name: 'Dodaj zdjęcie' }).click();
    await studio.getByLabel('Nagranie (MP3, WAV, OGG, M4A)').setInputFiles(wavFixture());
    await studio.getByLabel('Tytuł nagrania').fill('Próba nagrania');
    await studio.getByRole('button', { name: 'Dodaj nagranie' }).click();
    const uploaded = studio.locator('.asset-row').filter({ has: studio.locator('audio') });
    await uploaded.getByLabel('Tytuł nagrania').fill('Własne nagranie testowe');
    await uploaded.getByRole('button', { name: 'Zapisz nazwę' }).click();
    await uploaded.getByLabel('Nagranie (MP3, WAV, OGG, M4A)').setInputFiles(wavFixture());
    await uploaded.getByRole('button', { name: 'Zastąp plik' }).click();
    assert.equal(await uploaded.getByLabel('Tytuł nagrania').inputValue(), 'Własne nagranie testowe');
    console.log('PASS Studio: logowanie, formularze i Atlas z własnym zdjęciem oraz nagraniem.');

    await makeTrip(studio, 'Wyprawa Alfa');
    await studio.getByLabel('Nazwa dnia (opcjonalna)').fill('Rano');
    await studio.getByRole('button', { name: 'Dodaj dzień' }).click();
    await studio.getByLabel('Nazwa dnia (opcjonalna)').fill('Wieczór');
    await studio.getByRole('button', { name: 'Dodaj dzień' }).click();
    await studio.getByLabel('Miejsce w dniu 1').selectOption({ label: 'Punkt testowy' });
    await studio.getByRole('button', { name: 'Dodaj miejsce', exact: true }).first().click();
    await studio.getByLabel('Miejsce w dniu 1').selectOption({ label: 'Abanotubani' });
    await studio.getByRole('button', { name: 'Dodaj miejsce', exact: true }).first().click();
    await studio.getByRole('button', { name: 'Przesuń Abanotubani w górę' }).click();
    assert.match(await studio.locator('.studio-itinerary li').first().textContent(), /Abanotubani/);
    await studio.getByLabel('Miejsce w dniu 2').selectOption({ label: 'Punkt testowy' });
    await studio.getByRole('button', { name: 'Dodaj miejsce', exact: true }).last().click();
    const alpha = new URL(await studio.getByRole('link', { name: 'Otwórz widok uczestnika' }).getAttribute('href'), base).href;

    await makeTrip(studio, 'Wyprawa Beta');
    await studio.getByRole('button', { name: 'Dodaj dzień' }).click();
    await studio.getByLabel('Miejsce w dniu 1').selectOption({ label: 'Sighnaghi' });
    await studio.getByRole('button', { name: 'Dodaj miejsce', exact: true }).click();
    const beta = new URL(await studio.getByRole('link', { name: 'Otwórz widok uczestnika' }).getAttribute('href'), base).href;

    const guest = await browser.newContext(devices['iPhone 13']);
    assert.equal((await guest.request.get(base + '/studio/atlas')).status(), 401);
    const alphaGuide = await (await guest.request.get(alpha + 'guide.json')).json();
    const betaGuide = await (await guest.request.get(beta + 'guide.json')).json();
    assert.deepEqual(Object.values(alphaGuide.places).map(place => place.name), ['Abanotubani', 'Punkt testowy']);
    assert.deepEqual(Object.values(betaGuide.places).map(place => place.name), ['Sighnaghi']);
    const ownAudio = Object.values(alphaGuide.places).find(place => place.name === 'Punkt testowy')
      .media.find(media => media.kind === 'audio').path;
    assert.equal((await guest.request.get(new URL(ownAudio, beta).href)).status(), 404);
    assert.equal((await guest.request.get(new URL(ownAudio, alpha).href, { headers: { Range: 'bytes=100-199' } })).status(), 206);

    const page = await guest.newPage();
    page.setDefaultTimeout(10000);
    const errors = [];
    const tileRequests = [];
    page.on('pageerror', error => errors.push(error.message));
    await guest.route('https://tile.openstreetmap.org/**', route => {
      tileRequests.push(route.request().url());
      return route.fulfill({ contentType: 'image/png', body: photo });
    });
    await page.goto(alpha);
    await page.getByRole('heading', { name: 'Wyprawa Alfa' }).waitFor();
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.getByRole('link', { name: 'Mapa', exact: true }).click();
    assert.equal(await page.locator('.erti-marker').count(), 2);
    await page.locator('.erti-marker[aria-label="Punkt testowy"]').click();
    await page.getByRole('heading', { name: 'Punkt testowy' }).waitFor();
    await page.getByText('Zmieniony opis testowy <b>jako tekst</b>.').waitFor();
    assert(tileRequests.length > 0);
    await page.getByRole('button', { name: 'Zamknij', exact: true }).click();

    await page.getByRole('button', { name: 'Zapisz offline' }).click();
    await page.getByRole('button', { name: 'Zapisz materiały', exact: true }).click();
    await page.getByText('Materiały tej wyprawy są gotowe offline.').waitFor();
    await guest.setOffline(true);
    await page.reload();
    await page.getByRole('heading', { name: 'Mapa miejsc' }).waitFor();
    assert.equal(await page.locator('.erti-marker').count(), 0);
    await page.getByRole('button', { name: /Punkt testowy/ }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByText('Zmieniony opis testowy <b>jako tekst</b>.').waitFor();
    assert(await dialog.getByRole('img', { name: 'Zdjęcie testowe' }).evaluate(img => img.decode().then(() => img.naturalWidth > 0)));
    const audio = dialog.locator('audio');
    await audio.evaluate(node => { node.play().catch(() => {}); });
    await page.waitForFunction(() => document.querySelector('audio').currentTime > 0.1);
    const range = await page.evaluate(async path => {
      const response = await fetch(path, { headers: { Range: 'bytes=100-199' } });
      return [response.status, (await response.arrayBuffer()).byteLength];
    }, ownAudio);
    assert.deepEqual(range, [206, 100]);
    assert.deepEqual(errors, []);

    await guest.setOffline(false);
    studio.once('dialog', message => message.accept());
    await studio.getByRole('button', { name: 'Zmień link' }).click();
    assert.equal((await guest.request.get(beta)).status(), 404);
    await studio.getByRole('button', { name: 'Wyloguj' }).click();
    assert.equal((await author.request.get(base + '/studio/atlas')).status(), 401);
    console.log('PASS uczestnik: osobne wyprawy, chronione media, pinezki OSM, zapis i odtwarzanie offline.');
  } finally {
    await browser?.close();
    server.kill();
    await rm(dir, { recursive: true, force: true });
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
