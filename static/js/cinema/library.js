// Shared primitives for the picker, collections and detail dialogs.
export const $ = (selector, root = document) => root.querySelector(selector);
export const flags = window.roulette;
export const services = {plex: 'Plex', jellyfin: 'Jellyfin', emby: 'Emby'};
export const library = {service: flags.service, scope: flags.scope, facets: null};

export function el(tag, className = '', text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
}

export function icon(name, style = 'solid') {
    const glyph = el('i', 'fa-' + style + ' fa-' + name);
    glyph.setAttribute('aria-hidden', 'true');
    return glyph;
}

export function button(text, className, action, glyph) {
    const item = el('button', className);
    item.type = 'button';
    if (glyph) item.append(icon(glyph));
    if (text) item.append(text);
    item.addEventListener('click', action);
    return item;
}

export function link(text, url, className = '') {
    const anchor = el('a', className, text);
    anchor.href = url;
    anchor.target = '_blank';
    anchor.rel = 'noopener noreferrer';
    return anchor;
}

export function choices(label, options) {
    const select = el('select');
    select.setAttribute('aria-label', label);
    for (const [value, text] of options) select.add(new Option(text, value));
    return select;
}

export function searchBox(label) {
    const field = el('label', 'input-shell');
    const input = el('input');
    input.type = 'search';
    input.placeholder = label;
    input.setAttribute('aria-label', label);
    field.append(icon('magnifying-glass'), input);
    return field;
}

export function empty(title, hint, glyph = 'film') {
    const body = el('div', 'empty');
    body.append(icon(glyph), el('h3', '', title), el('p', '', hint));
    return body;
}

const clock = new Intl.DateTimeFormat(undefined, {hour: 'numeric', minute: '2-digit'});

export function localTime(date) {
    return clock.format(date);
}

export function duration(movie) {
    const h = Number(movie.duration_hours) || 0;
    const m = Number(movie.duration_minutes) || 0;
    return [h && h + 'h', m && m + 'm'].filter(Boolean).join(' ');
}

export const moviesLabel = count => count.toLocaleString() + (count === 1 ? ' movie' : ' movies');

export function metadata(movie) {
    return [movie.year, duration(movie), movie.contentRating].filter(Boolean).join(' · ');
}

export function tmdbImage(path, size = 'w342') {
    return path && path.startsWith('/') ? 'https://image.tmdb.org/t/p/' + size + path : '';
}

export function thumbnail(movie, className = 'poster-art') {
    const frame = el('span', className);
    const fallback = el('span', 'art-fallback');
    let placeholder;
    if ('profile_path' in movie) {
        placeholder = icon('user');
    } else {
        placeholder = el('img');
        placeholder.src = '/static/icons/icon-mark.svg';
        placeholder.alt = '';
    }
    fallback.setAttribute('aria-hidden', 'true');
    fallback.append(placeholder, el('span', '', movie.title));
    frame.append(fallback);
    const url = movie.poster ? movie.poster + '?size=small' : tmdbImage(movie.profile_path || movie.poster_path);
    if (url) {
        const img = el('img');
        img.alt = '';
        img.loading = 'lazy';
        img.decoding = 'async';
        img.addEventListener('load', () => fallback.remove(), {once: true});
        img.addEventListener('error', () => img.remove(), {once: true});
        img.src = url;
        frame.append(img);
    }
    return frame;
}

export function movieRow(movie, action, subtitle = metadata(movie)) {
    const row = button('', 'movie-row', action);
    const contents = el('span');
    contents.append(el('strong', '', movie.title), el('span', 'card-sub', subtitle));
    row.append(thumbnail(movie, 'mini-art'), contents, icon('chevron-right'));
    return row;
}

export function card(movie, action, subtitle = metadata(movie)) {
    const item = el('article', 'poster-card');
    const open = button('', 'poster-link', action);
    open.title = movie.title;
    open.append(thumbnail(movie), el('span', 'card-title', movie.title), el('span', 'card-sub', subtitle));
    item.append(open);
    return item;
}

const noticeBox = $('#notice');
let noticeTimer;
let noticeTime;
let noticePointed = false;

// A notice waits while someone is pointing at it or has its button focused.
function scheduleNotice() {
    clearTimeout(noticeTimer);
    if (noticePointed || noticeBox.contains(document.activeElement)) return;
    noticeTimer = setTimeout(() => { noticeBox.hidden = true; }, noticeTime);
}
if (noticeBox) {
    for (const [type, inside] of [['pointerenter', true], ['pointerleave', false]]) {
        noticeBox.addEventListener(type, () => {
            noticePointed = inside;
            scheduleNotice();
        });
    }
    // A click clears whatever the notice covers. Safari sends no pointerleave
    // for an element that disappears under the pointer.
    noticeBox.addEventListener('click', () => {
        noticePointed = false;
        noticeBox.hidden = true;
    });
    noticeBox.addEventListener('focusin', scheduleNotice);
    noticeBox.addEventListener('focusout', scheduleNotice);
}

export function placeNotice() {
    // Keep alerts above the active dialog, even after a nested panel closes.
    const notice = noticeBox;
    const host = Array.from(document.querySelectorAll('dialog[open]')).pop() || document.body;
    if (notice && notice.parentNode !== host) {
        noticePointed = false;
        host.append(notice);
    }
    return notice;
}

export function notify(message, error = false, undo) {
    const notice = placeNotice();
    if (!notice) return;
    notice.setAttribute('role', error ? 'alert' : 'status');
    notice.textContent = message;
    if (undo) notice.append(button('Undo', 'notice-undo', undo));
    notice.hidden = false;
    noticeTime = undo ? 7000 : 3200;
    scheduleNotice();
}

export async function api(url, {signal, body, timeout = 20000, text = false, allowBuilding = false} = {}) {
    const controller = new AbortController();
    const cancel = () => controller.abort();
    signal?.throwIfAborted?.();
    signal?.addEventListener('abort', cancel, {once: true});
    const timer = setTimeout(cancel, timeout);
    try {
        const options = {signal: controller.signal, headers: {Accept: 'application/json'}, cache: 'no-store'};
        if (library.scope) options.headers['X-Library-Scope'] = library.scope;
        if (body !== undefined) {
            options.method = 'POST';
            options.headers['Content-Type'] = 'application/json';
            options.headers['X-CSRFToken'] = $('meta[name="csrf-token"]').content;
            options.body = JSON.stringify(body);
        }
        const response = await fetch(url, options);
        if (response.redirected && new URL(response.url).origin === location.origin) {
            const target = new URL(response.url);
            if (target.pathname === '/login') target.searchParams.set('next', location.pathname + location.search);
            location.assign(target);
            throw new Error('Your session expired. Please sign in again.');
        }
        if (text && response.ok) return await response.text();
        const data = await response.json().catch(() => null);
        // Only the main picker knows how to start a rebuild and poll for progress.
        if (data?.loading_in_progress && !allowBuilding) {
            throw new Error('Plex is indexing your library. Try again shortly.');
        }
        if (!response.ok || data === null) {
            const error = new Error(data?.error || (response.status === 400 && body
                ? 'Refresh this page and try again.' : 'The server couldn’t complete that request.'));
            error.status = response.status;
            throw error;
        }
        return data;
    } catch (error) {
        if (signal?.aborted) throw error;
        if (controller.signal.aborted) throw new Error('The server took too long to respond. Try again.');
        if (error instanceof TypeError) throw new Error('Connection interrupted. Check your network and try again.');
        throw error;
    } finally {
        clearTimeout(timer);
        signal?.removeEventListener('abort', cancel);
    }
}

export function parameters(values) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(values)) {
        for (const entry of Array.isArray(value) ? value : [value]) {
            if (entry !== undefined && entry !== null && entry !== '') params.append(key, entry);
        }
    }
    return params;
}

export function discover(values, signal, {allowBuilding = false} = {}) {
    return api('/api/discovery?' + parameters({...values, scope: library.scope}), {signal, timeout: 30000, allowBuilding});
}

export function debounce(action, delay = 200) {
    let timer;
    return (...args) => {
        clearTimeout(timer);
        timer = setTimeout(() => action(...args), delay);
    };
}

// Phones show a window as a sheet on the bottom edge. The style sheet decides when.
const isSheet = dialog => getComputedStyle(dialog).getPropertyValue('--sheet').trim() === '1';
export const calm = matchMedia('(prefers-reduced-motion: reduce)');
const slide = (dialog, from, to) => dialog.animate(
    {transform: [`translateY(${from})`, `translateY(${to})`]},
    {duration: calm.matches ? 0 : 220, easing: 'cubic-bezier(.32, .72, 0, 1)', fill: 'forwards'});

/** Close a window at the viewer's request. A sheet leaves through the bottom edge. */
export function dismiss(dialog, dragged = 0) {
    if (!isSheet(dialog) || calm.matches) {
        dialog.close();
        dialog.style.transform = '';
        return;
    }
    if (dialog.classList.contains('leaving')) return;
    dialog.classList.add('leaving');
    const motion = slide(dialog, dragged + 'px', '100%');
    motion.onfinish = () => {
        dialog.close();
        dialog.classList.remove('leaving');
        dialog.style.transform = '';
        motion.cancel();
    };
}

function swipeToClose(dialog) {
    let start = null;
    let dragging = false;
    let dragged = 0;
    let speed = 0;
    let time = 0;
    dialog.addEventListener('touchstart', event => {
        start = null;
        if (event.touches.length > 1 || !isSheet(dialog) || event.target.closest('input, select, textarea')) return;
        // Pulling down on something already scrolled moves its content first.
        for (let node = event.target; node !== dialog.parentElement; node = node.parentElement) {
            if (node.scrollTop > 0) return;
        }
        start = {x: event.touches[0].clientX, y: event.touches[0].clientY};
        dragged = speed = 0;
        time = event.timeStamp;
    }, {passive: true});
    dialog.addEventListener('touchmove', event => {
        if (!start) return;
        const down = event.touches[0].clientY - start.y;
        if (!dragging) {
            const across = Math.abs(event.touches[0].clientX - start.x);
            if (!down && !across) return;
            if (down <= across || !event.cancelable) {
                start = null;
                return;
            }
            dragging = true;
        }
        event.preventDefault();
        const next = Math.max(0, down);
        speed = (next - dragged) / Math.max(1, event.timeStamp - time);
        dragged = next;
        time = event.timeStamp;
        dialog.style.transform = `translateY(${dragged}px)`;
    }, {passive: false});
    function release(event) {
        if (!dragging) return;
        dragging = false;
        start = null;
        const flicked = speed > .5 && dragged > 24;
        if (event.type === 'touchend' && (flicked || dragged > dialog.offsetHeight * .3)) return dismiss(dialog, dragged);
        dialog.style.transform = '';
        const motion = slide(dialog, dragged + 'px', '0px');
        motion.onfinish = () => motion.cancel();
    }
    dialog.addEventListener('touchend', release);
    dialog.addEventListener('touchcancel', release);
}
document.querySelectorAll('dialog').forEach(swipeToClose);

// A closed panel cancels its own async work. Nested panels return focus to the opener.
export function panel(title, className = '') {
    const dialog = el('dialog', 'panel ' + className);
    const head = el('div', 'panel-head');
    const heading = el('h2', '', title);
    const close = button('', 'icon-btn', () => dismiss(dialog), 'xmark');
    close.setAttribute('aria-label', 'Close');
    head.append(heading, close);
    const content = el('div', 'panel-content');
    const controller = new AbortController();
    dialog.setAttribute('aria-label', title);
    dialog.append(head, content);
    document.body.append(dialog);
    dialog.addEventListener('close', () => {
        controller.abort();
        if ($('#notice', dialog)) placeNotice();
        dialog.remove();
    }, {once: true});
    swipeToClose(dialog);
    dialog.showModal();
    return {dialog, content, heading, signal: controller.signal};
}

export async function loadPanel(view, action) {
    const {content, signal} = view;
    content.replaceChildren(el('p', 'muted', 'Loading…'));
    try {
        await action();
    } catch (err) {
        if (signal.aborted) return;
        content.replaceChildren(el('p', 'error-copy', err.message),
            button('Try again', 'action compact', () => loadPanel(view, action)));
    }
}

export function closePanels() {
    Array.from(document.querySelectorAll('dialog[open]')).reverse().forEach(dialog => dialog.close());
}

function onBackdrop(event) {
    const dialog = event.target;
    if (!(dialog instanceof HTMLDialogElement)) return false;
    const rect = dialog.getBoundingClientRect();
    return event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom;
}
// Selecting text can start in a field and end on the backdrop. Only a press
// that also began outside the window closes it.
let pressedBackdrop = false;
document.addEventListener('pointerdown', event => { pressedBackdrop = onBackdrop(event); });
document.addEventListener('click', event => {
    const close = event.target.closest('[data-close]');
    if (close) dismiss(close.closest('dialog'));
    else if (pressedBackdrop && onBackdrop(event)) dismiss(event.target);
});

export function updateBookmark(control, movie) {
    const saved = Boolean(movie.saved);
    const label = saved ? 'Remove from saved' : 'Save movie';
    control.dataset.save = movie.id;
    control.setAttribute('aria-pressed', String(saved));
    control.setAttribute('aria-label', label + ' · ' + movie.title);
    control.title = control.id === 'saveButton' ? label + ' (S)' : label;
    control.replaceChildren(icon('bookmark', saved ? 'solid' : 'regular'));
}

const saving = new Set();
async function setSaved(id, saved) {
    if (saving.has(id)) return;
    saving.add(id);
    try {
        const data = await api('/api/library/saved', {body: {scope: library.scope, id, saved}});
        document.dispatchEvent(new CustomEvent('saved-change', {detail: data}));
        if (saved) notify('Saved to Library');
        else notify('Removed from saved movies', false, () => setSaved(id, true));
    } catch (err) {
        notify(err.message, true);
    } finally {
        saving.delete(id);
    }
}

export function toggleSaved(control) {
    if (control.dataset.save) setSaved(control.dataset.save, control.getAttribute('aria-pressed') !== 'true');
}

export function libraryCard(movie, action) {
    const item = card(movie, action, [movie.year, duration(movie)].filter(Boolean).join(' · '));
    const save = button('', 'bookmark', () => toggleSaved(save));
    updateBookmark(save, movie);
    item.append(save);
    return item;
}

function historyIds(key) {
    if (!library[key]) {
        let ids;
        try {
            ids = JSON.parse(sessionStorage.getItem(key + ':' + library.scope));
        } catch { /* Same-tab history still works in memory. */ }
        library[key] = Array.isArray(ids) ? ids.filter(id => typeof id === 'string').slice(0, 40) : [];
    }
    return library[key];
}

export const recentIds = () => historyIds('picks');
export const previousId = () => historyIds('back')[1];

export function shuffleSession() {
    if (library.shuffle) return library.shuffle;
    const key = 'shuffle:' + library.scope;
    try { library.shuffle = sessionStorage.getItem(key); } catch {}
    if (!library.shuffle) {
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        library.shuffle = Array.from(bytes, n => n.toString(16).padStart(2, '0')).join('');
        try { sessionStorage.setItem(key, library.shuffle); } catch {}
    }
    return library.shuffle;
}

function storeHistory() {
    try {
        sessionStorage.setItem('picks:' + library.scope, JSON.stringify(library.picks));
        sessionStorage.setItem('back:' + library.scope, JSON.stringify(library.back));
    } catch { /* Private browsing may disable storage. */ }
}

/** Forget the picks made in this tab. The result brings them back. */
export function clearHistory() {
    const before = {shuffle: shuffleSession(), picks: historyIds('picks'), back: historyIds('back')};
    library.shuffle = null;
    try { sessionStorage.removeItem('shuffle:' + library.scope); } catch {}
    for (const key of ['picks', 'back']) {
        library[key] = [];
        try { sessionStorage.removeItem(key + ':' + library.scope); } catch { /* Storage is optional. */ }
    }
    return () => {
        // Movies opened since then stay in front.
        library.picks = [...new Set([...recentIds(), ...before.picks])].slice(0, 40);
        library.back = [...historyIds('back'), ...before.back].filter((id, i, all) => id !== all[i - 1]).slice(0, 40);
        library.shuffle = before.shuffle;
        try { sessionStorage.setItem('shuffle:' + library.scope, library.shuffle); } catch { /* Storage is optional. */ }
        storeHistory();
    };
}

export function remember(movie, source) {
    // Recents are unique for browsing and shuffle avoidance. Back keeps the
    // actual sequence and advances only after the previous movie has loaded.
    const back = historyIds('back');
    if (source === 'previous' && movie.id === back[1]) back.shift();
    else if (movie.id !== back[0]) back.unshift(movie.id);
    library.back = back.slice(0, 40);
    library.picks = [movie.id, ...recentIds().filter(id => id !== movie.id)].slice(0, 40);
    storeHistory();
}

export function bindMovieRows(container, movies, selectMovie) {
    container.replaceChildren(...movies.map(movie => movieRow(movie, () => selectMovie(movie.id))));
}

// Modern's home page can be the Homepage widget, which only shows random movies.
export function goToPick(params) {
    location.assign((window.cinemaMode ? '/?' : '/discover?') + parameters({...params, scope: library.scope}));
}
