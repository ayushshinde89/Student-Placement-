// Mobile sidebar
const side = document.querySelector('.side');
document.addEventListener('click', e => {
    const t = e.target;
    if (t.closest('.menu-btn')) side.classList.toggle('open');
    else if (side && (!t.closest('.side') || t.closest('.nav'))) side.classList.remove('open');

    if (t.closest('[data-dismiss]')) t.closest('.alert').remove();

    const pw = t.closest('[data-toggle-pw]');
    if (pw) {
        const input = pw.parentElement.querySelector('input');
        input.type = input.type === 'password' ? 'text' : 'password';
        pw.textContent = input.type === 'password' ? 'Show' : 'Hide';
    }
});

// Ask before Select / Reject
document.addEventListener('submit', e => {
    const msg = e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
});

// Instant search: <input data-filter="#id"> hides rows / cards that do not match
document.querySelectorAll('[data-filter]').forEach(box => {
    box.addEventListener('input', () => {
        const q = box.value.trim().toLowerCase();
        document.querySelectorAll(box.dataset.filter + ' [data-row]').forEach(row => {
            row.style.display = row.textContent.toLowerCase().includes(q) ? '' : 'none';
        });
    });
});
