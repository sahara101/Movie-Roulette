// Keep the server-rendered forms and password-manager integration intact.
for (const input of document.querySelectorAll('.input-with-icon input[type=password]')) {
    const reveal = document.createElement('button');
    const icon = document.createElement('span');
    icon.setAttribute('aria-hidden', 'true');
    reveal.type = 'button';
    reveal.className = 'password-visibility';
    reveal.setAttribute('aria-controls', input.id);
    reveal.append(icon);
    input.parentElement.append(reveal);

    function show(visible) {
        input.type = visible ? 'text' : 'password';
        const label = input.id === 'confirm_password' ? 'password confirmation' : 'password';
        reveal.setAttribute('aria-label', (visible ? 'Hide ' : 'Show ') + label);
        icon.className = 'fa-solid ' + (visible ? 'fa-eye-slash' : 'fa-eye');
    }

    show(false);
    reveal.addEventListener('click', () => show(input.type === 'password'));
    input.form?.addEventListener('submit', () => show(false));
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) show(false);
    });
}
