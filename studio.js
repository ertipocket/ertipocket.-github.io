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
