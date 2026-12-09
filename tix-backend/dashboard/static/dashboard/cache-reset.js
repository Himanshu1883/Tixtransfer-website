const cacheForm = document.getElementById('storefront-cache-reset');
cacheForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = cacheForm.querySelector('button');
  const status = cacheForm.querySelector('[role="status"]');
  if (button.disabled) return;
  button.disabled = true;
  status.textContent = 'Clearing…';
  try {
    const response = await fetch(cacheForm.action, {
      method: 'POST',
      body: new FormData(cacheForm),
      redirect: 'error'
    });
    const result = await response.json();
    status.textContent = result.message;
  } catch {
    status.textContent = 'Reset unconfirmed. Check your session and retry.';
  } finally {
    button.disabled = false;
  }
});
