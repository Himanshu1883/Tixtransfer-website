(() => {
  const toggle = document.querySelector('.signin-toggle');
  if (toggle) toggle.addEventListener('click', () => {
    const input = document.getElementById(toggle.getAttribute('aria-controls'));
    const visible = input.type === 'password';
    input.type = visible ? 'text' : 'password';
    toggle.classList.toggle('is-visible', visible);
    toggle.setAttribute('aria-label', visible ? 'Hide password' : 'Show password');
    toggle.setAttribute('aria-pressed', String(visible));
  });
  const email = document.querySelector('.signin input[name=email]');
  if (email) { email.autocomplete = 'email'; email.placeholder = 'Enter your email'; }
  const password = document.querySelector('.signin input[name=password]');
  if (password) { password.autocomplete = 'current-password'; password.placeholder = 'Enter your password'; }
  const form = document.querySelector('.signin form');
  form?.addEventListener('submit', () => {
    const button = form.querySelector('.signin-submit');
    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    button.querySelector('span').textContent = 'Signing in…';
  });
  window.addEventListener('pageshow', () => {
    const button = form?.querySelector('.signin-submit');
    if (button) { button.disabled = false; button.removeAttribute('aria-busy'); button.querySelector('span').textContent = 'Login to Dashboard'; }
  });
})();
