const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { mkdtemp, readFile, rm } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { chromium, devices } = require('playwright');

const password = 'erti-test-password-only';
const photoCaption = 'Zdjęcie testowe. ' + 'Dłuższy opis miejsca, ciekawostka i wspomnienie z podróży. '.repeat(15) + '\nDrugi akapit.';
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
  const command = process.env.ERTI_TEST_HOSTED ? ['tests/serve_hosted.py', dir] :
    ['server.py', '--port', '0', '--state-dir', dir, '--demo'];
  const server = spawn('python3', command, {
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
    assert.equal((await fetch(base + '/healthz')).status, 200);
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
    const create = studio.locator('form[action="/studio/place/new"]');
    await create.getByLabel('Nazwa miejsca').fill('Punkt testowy');
    await create.getByLabel('Nazwa gruzińska lub ormiańska').fill('თბილისი');
    await create.getByLabel('Kraj').selectOption('GE');
    await create.getByLabel('Region').selectOption('Tbilisi');
    await create.getByLabel('Kategoria pinezki').selectOption('cave');
    await studio.route('**/studio/geocode?**', route => route.fulfill({ json: [
      { label: 'Punkt mapy testowy', latitude: 41.72, longitude: 44.78 },
    ] }));
    await author.route('https://tile.openstreetmap.org/**', route => route.abort());
    await create.getByLabel('Miejscowość lub zabytek').fill('Tbilisi');
    await create.getByRole('button', { name: 'Szukaj na mapie' }).click();
    await create.getByRole('button', { name: 'Punkt mapy testowy' }).click();
    assert.equal(await create.getByLabel('Szerokość geograficzna').inputValue(), '41.720000');
    await create.locator('[data-atlas-map]').click({ position: { x: 100, y: 120 } });
    assert.notEqual(await create.getByLabel('Szerokość geograficzna').inputValue(), '41.720000');
    await create.getByLabel('Szerokość geograficzna').fill('41.72');
    await create.getByLabel('Długość geograficzna').fill('44.78');
    await create.getByLabel('Źródła historyczne', { exact: false }).fill('Prywatny rękopis testowy');
    await studio.getByLabel('Opis', { exact: true }).fill('Pierwsza wersja testowa.');
    const photo = await readFile(join(root, 'assets', 'icon-192.png'));
    await create.getByLabel('Zdjęcia', { exact: true }).setInputFiles([
      { name: 'pierwsze.png', mimeType: 'image/png', buffer: photo },
      { name: 'drugie.png', mimeType: 'image/png', buffer: photo },
    ]);
    await create.getByLabel('Nagrania', { exact: true }).setInputFiles([
      { ...wavFixture(), name: 'nagranie-pierwsze.wav' },
      { ...wavFixture(), name: 'nagranie-drugie.wav' },
    ]);
    await create.getByRole('button', { name: 'Dodaj miejsce' }).click();
    await studio.getByRole('heading', { name: 'Punkt testowy' }).waitFor();
    assert.equal(await studio.locator('.asset-row img').count(), 2);
    assert.equal(await studio.locator('.asset-row audio').count(), 2);
    await studio.getByLabel('Opis', { exact: true }).fill('## Śródtytuł\n\n**Wyróżniony** [link](https://example.org)\n\nZmieniony opis testowy <b>jako tekst</b>.');
    await studio.getByRole('button', { name: 'Zapisz zmiany' }).click();
    await studio.getByLabel('Zdjęcie (JPG, PNG, WebP)').filter({ visible: true }).first().setInputFiles({
      name: 'test.png', mimeType: 'image/png', buffer: photo,
    });
    await studio.locator('form[action$="/photo"]').getByLabel('Podpis zdjęcia').fill(photoCaption);
    await studio.getByRole('button', { name: 'Dodaj zdjęcie' }).click();
    const photoRow = studio.locator('.asset-row').filter({ has: studio.locator('img') }).last();
    assert.equal(await photoRow.getByLabel('Podpis zdjęcia').inputValue(), photoCaption);
    assert.equal(await photoRow.getByLabel('Podpis zdjęcia').getAttribute('maxlength'), '1500');
    await photoRow.getByLabel('Podpis zdjęcia').fill(photoCaption + ' Zmieniono.');
    await photoRow.getByRole('button', { name: 'Zapisz podpis' }).click();
    assert.equal(await photoRow.getByLabel('Podpis zdjęcia').inputValue(), photoCaption + ' Zmieniono.');
    const uploadAudio = studio.locator('form[action$="/audio"]');
    await uploadAudio.getByLabel('Nagranie (MP3, WAV, OGG, M4A)').setInputFiles(wavFixture());
    await uploadAudio.getByLabel('Tytuł nagrania').fill('Próba nagrania');
    await studio.getByRole('button', { name: 'Dodaj nagranie' }).click();
    const uploaded = studio.locator('.asset-row').filter({ has: studio.locator('audio') }).last();
    await uploaded.getByLabel('Tytuł nagrania').fill('Własne nagranie testowe');
    await uploaded.getByRole('button', { name: 'Zapisz nazwę' }).click();
    await uploaded.getByLabel('Nagranie (MP3, WAV, OGG, M4A)').setInputFiles(wavFixture());
    await uploaded.getByRole('button', { name: 'Zastąp plik' }).click();
    assert.equal(await uploaded.getByLabel('Tytuł nagrania').inputValue(), 'Własne nagranie testowe');
    await studio.getByRole('link', { name: 'Atlas Erti', exact: true }).last().click();
    await studio.getByLabel('Szukaj w Atlasie').fill('თბილისი');
    await studio.locator('.atlas-filters').getByLabel('Kraj').selectOption('GE');
    await studio.locator('.atlas-filters').getByLabel('Region').selectOption('Tbilisi');
    await studio.getByRole('button', { name: 'Filtruj' }).click();
    assert.equal(await studio.locator('.studio-list li').count(), 1);
    console.log('PASS Studio: logowanie, pinezka, filtrowanie, wieloplikowe zdjęcia oraz własne nagranie.');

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
    assert.equal(JSON.stringify(alphaGuide).includes('Prywatny rękopis testowy'), false);
    assert.equal(JSON.stringify(alphaGuide).includes('historical_sources'), false);
    const betaGuide = await (await guest.request.get(beta + 'guide.json')).json();
    assert.deepEqual(Object.values(alphaGuide.places).map(place => place.name), ['Abanotubani', 'Punkt testowy']);
    assert.deepEqual(Object.values(betaGuide.places).map(place => place.name), ['Sighnaghi']);
    const ownAudio = Object.values(alphaGuide.places).find(place => place.name === 'Punkt testowy')
      .media.find(media => media.name === 'Własne nagranie testowe').path;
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
    await page.getByRole('heading', { name: 'Śródtytuł' }).waitFor();
    assert.equal(await page.locator('.photo-caption').last().textContent(), photoCaption + ' Zmieniono.');
    assert.equal(await page.getByRole('link', { name: 'link', exact: true }).getAttribute('href'), 'https://example.org');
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
    assert(await dialog.getByRole('img', { name: photoCaption + ' Zmieniono.' }).evaluate(img => img.decode().then(() => img.naturalWidth > 0)));
    const audio = dialog.locator('audio[aria-label="Własne nagranie testowe"]');
    await audio.evaluate(node => { node.play().catch(() => {}); });
    await page.waitForFunction(() => document.querySelector('audio[aria-label="Własne nagranie testowe"]').currentTime > 0.1);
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
    await studio.getByRole('link', { name: 'Kopia bazy' }).click();
    const backupResponse = await author.request.get(base + '/studio/backup/export');
    assert.equal(backupResponse.status(), 200);
    const backup = await backupResponse.body();
    assert.equal(backup.subarray(0, 2).toString(), 'PK');
    assert.equal((await guest.request.get(base + '/studio/backup/export')).status(), 401);
    await makeTrip(studio, 'Wyprawa po wykonaniu kopii');
    await studio.getByRole('link', { name: 'Kopia bazy' }).click();
    await studio.getByLabel('Kopia ZIP').setInputFiles({ name: 'kopie.zip', mimeType: 'application/zip', buffer: Buffer.from('not a zip') });
    await studio.getByRole('checkbox').check();
    await studio.getByRole('button', { name: 'Odtwórz bazę' }).click();
    await studio.getByText('Kopia Erti Pocket jest uszkodzona lub ma nieobsługiwany format.').waitFor();
    await studio.getByLabel('Kopia ZIP').setInputFiles({ name: 'kopie.zip', mimeType: 'application/zip', buffer: backup });
    await studio.getByRole('button', { name: 'Odtwórz bazę' }).click();
    await studio.getByText('Odtworzono bazę wraz z materiałami.').waitFor();
    assert.equal((await guest.request.get(new URL(ownAudio, alpha).href)).status(), 200);
    await studio.getByRole('link', { name: 'Wyprawy', exact: true }).click();
    assert.equal(await studio.getByText('Wyprawa po wykonaniu kopii').count(), 0);
    assert.equal(await studio.getByText('Wyprawa Alfa', { exact: true }).count(), 1);
    await studio.getByRole('button', { name: 'Wyloguj' }).click();
    assert.equal((await author.request.get(base + '/studio/atlas')).status(), 401);
    console.log('PASS uczestnik: izolacja wypraw, pinezki OSM, formatowanie, odtwarzanie offline.');
    console.log('PASS kopia: eksport ZIP, odrzucenie uszkodzonej kopii i przywrócenie wyprawy oraz plików.');
  } finally {
    await browser?.close();
    if (server.exitCode === null && server.signalCode === null) {
      const exited = new Promise(resolve => server.once('exit', resolve));
      server.kill();
      await exited;
    }
    await rm(dir, { recursive: true, force: true });
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
