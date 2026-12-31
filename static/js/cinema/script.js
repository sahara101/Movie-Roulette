import {
    $, api, bindMovieRows, button, clearHistory, closePanels, debounce, discover, el, empty, flags, goToPick,
    library, link, loadPanel, movieRow, moviesLabel, notify, panel, previousId, recentIds, services, shuffleSession, updateBookmark,
} from './library.js';
import {defaultFilters, filterQuery, readSelection, setupFilters, withoutExpiredTime} from './filters.js';
import {releaseNotes} from './notes.js';
import {presentPick, setupFeature, showWelcome} from './feature.js';
import {initialCollection, setupCollections} from './shelves.js';
import {setupDevices, showClients} from './playback.js';
import {readyWheel, spinWheel} from './wheel.js';

const collections = document.body.dataset.page === 'library';
const randomGrid = Boolean($('#randomGrid'));
const requested = new URLSearchParams(location.search);
let filters = readSelection(requested);
let controller;
let retryTimer;
let building = false;
let initialized = false;
let lastSync = 0;

function waiting(title, message = '', retry = null, label = 'Try again') {
    $('#messageContainer').hidden = false;
    $('#statusTitle').textContent = title;
    $('#statusHint').textContent = message;
    if ($('#adjustFilters')) $('#adjustFilters').hidden = true;
    $('#retryButton').hidden = !retry;
    $('#retryButton').textContent = label;
    $('#retryButton').onclick = retry;
    if ($('#settingsLink')) $('#settingsLink').hidden = !retry;
    $('#progress').hidden = !building;
    for (const section of document.querySelectorAll('main > section:not(#messageContainer)')) section.hidden = true;
}

function syncTracking() {
    if (flags.tracking === 'none' || Date.now() - lastSync < 30000) return;
    lastSync = Date.now();
    api('/api/tracking/sync', {body: {}}).catch(() => {});
}

function splashGone() {
    const splash = $('#splash-overlay');
    if (!splash) return;
    return new Promise(resolve => new MutationObserver((changes, observer) => {
        if (splash.isConnected) return;
        observer.disconnect();
        resolve();
    }).observe(document.body, {childList: true}));
}

async function checkUpdates() {
    const data = await api('/api/check_version').catch(() => null);
    if (!data?.update_available || !data.show_popup || $('#versionUpdate')) return;
    const update = button('Version ' + data.latest_version + ' available', 'text-btn', () => {
        const {dialog, content} = panel('Movie Roulette ' + data.latest_version);
        content.append(el('p', 'muted', 'You have version ' + data.current_version + '.'), releaseNotes(data.changelog));
        dialog.addEventListener('close', () => {
            update.remove();
            api('/api/dismiss_update', {body: {version: data.latest_version}}).catch(() => {});
        }, {once: true});
        const actions = el('div', 'panel-actions');
        actions.append(button('Dismiss', 'action', () => dialog.close()));
        if (data.download_url?.startsWith('https://github.com/')) {
            actions.append(link('View release', data.download_url, 'action primary'));
        }
        content.append(actions);
    });
    update.id = 'versionUpdate';
    $('.library-footer').append(update);
    await splashGone();
    // Announce it on the start screen. During a movie, a shuffle or another dialog it waits in the footer.
    if (!$('#welcome').hidden && !$('dialog[open], .wheel')) update.click();
}

function showLibrary(data) {
    library.service = data.service;
    library.scope = data.scope;
    if (data.facets) library.facets = data.facets;
    if (flags.widget) return;
    if (data.services) {
        const select = $('#switch_service');
        select.replaceChildren(...data.services.map(server => new Option(services[server], server)));
        select.value = data.service;
        select.disabled = data.services.length <= 1;
    }
    $('#librarySummary').textContent = moviesLabel(data.total) + ' · ' + data.unwatched.toLocaleString() + ' unwatched';
    $('.library-footer').hidden = false;
}

function pick(id, source = 'search', criteria = {}) {
    closePanels();
    if (collections) return goToPick({id, ...criteria});
    requestPick({id, source});
}

function changeFilters(next) {
    requestPick({next});
}

function busy(state) {
    document.querySelectorAll('[data-spin]').forEach(control => {
        control.disabled = state;
        control.setAttribute('aria-busy', String(state));
    });
    $('#main').setAttribute('aria-busy', String(state));
}

async function requestPick({id, source, next = filters, initial = false} = {}) {
    controller?.abort();
    controller = new AbortController();
    const {signal} = controller;
    clearTimeout(retryTimer);
    const mode = randomGrid ? 'grid' : collections ? 'browse' :
        initial && !id && !flags.auto && !requested.has('spin') ? 'options' : 'spin';
    if (mode === 'spin' && !id && !source && (!initial || requested.has('spin'))) readyWheel();
    if (!initialized && mode === 'spin') waiting('Choosing a movie…');
    // A pick can supersede the welcome summary, even on a slow server.
    if (mode !== 'options') busy(true);
    try {
        if (id) next = withoutExpiredTime(next);
        const data = await discover({
            mode, id, ...(randomGrid ? {} : collections ? initialCollection() : filterQuery(next)),
            facets: library.facets ? undefined : '1',
            shuffle: mode === 'spin' ? shuffleSession() : undefined,
            recent: mode === 'spin' ? recentIds()[0] : undefined,
        }, signal, {allowBuilding: true});
        if (signal.aborted) return;
        if (data.loading_in_progress) {
            if (building && data.failed) {
                throw new Error('Plex couldn’t load your library. Check the connection and selected libraries, then try again.');
            }
            if (!building) {
                building = true;
                $('#progress').removeAttribute('value');
                waiting('Building your library', 'You can leave this page open while Plex indexes your movies.');
                await api('/start_loading?' + new URLSearchParams({scope: library.scope || ''}), {signal});
            }
            if (data.completed_sections && data.total_sections) {
                $('#statusHint').textContent = data.completed_sections + ' of ' + data.total_sections + ' libraries indexed';
                $('#progress').value = data.completed_sections / data.total_sections;
            }
            if (!signal.aborted) retryTimer = setTimeout(() => requestPick({id, source, next, initial}), 3000);
            return;
        }
        building = false;
        showLibrary(data);
        $('#messageContainer').hidden = true;
        if (randomGrid) {
            const {setupGrid} = await import('./grid.js');
            if (signal.aborted) return;
            $('.random-picks').hidden = false;
            $('.random-picks').inert = false;
            setupGrid(data);
        } else if (collections) {
            $('.collections').hidden = false;
            $('.collections').inert = false;
            setupCollections(data, pick);
        } else if (!data.total) {
            waiting('No movies in this library', 'Check the selected libraries or switch media servers.', initialize);
        } else if (mode === 'options') {
            if (!data.unwatched) filters = {...filters, watch_status: 'all'};
            showWelcome(data);
        } else if (!data.movie) {
            const unwatchedOnly = next.watch_status === 'unwatched' && !data.unwatched;
            waiting(unwatchedOnly ? 'You’re all caught up' : 'No movies match',
                unwatchedOnly ? 'Include movies you’ve seen to find a favourite worth another watch.' : 'Try a different selection or choose from the whole library.',
                () => changeFilters({...defaultFilters(), watch_status: 'all'}), 'Pick from all movies');
            if ($('#settingsLink')) $('#settingsLink').hidden = true;
            if ($('#filterDialog')) {
                const controls = $('#messageContainer .actions');
                if (!$('#adjustFilters')) {
                    const adjust = button('Adjust filters', 'action', () => $('#filterButton').click());
                    adjust.id = 'adjustFilters';
                    controls.append(adjust);
                }
                $('#adjustFilters').hidden = false;
                filters = next;
            }
        } else {
            filters = next;
            const origin = source || (id ? 'search' : 'spin');
            const again = !$('#movieContent').hidden;
            presentPick(data, filters, origin);
            // Only a drawn movie spins. Chosen titles and automatic picks open directly.
            if (origin === 'spin' && (!initial || requested.has('spin'))) spinWheel(data, again);
            if (data.pool_reset) notify(data.count === 1
                ? 'Only one movie matches these filters.' : 'You’ve seen every matching pick. Shuffling again.');
            if (!flags.widget || requested.size) {
                const pick = {scope: library.scope, id: data.movie.id, filters, source: origin};
                history.replaceState(flags.widget ? null : {pick}, '', location.pathname);
                for (const key of [...requested.keys()]) requested.delete(key);
            }
        }
        if (!initialized && !flags.widget) {
            setupDevices();
            syncTracking();
            checkUpdates();
            setInterval(checkUpdates, 3600000);
        }
        initialized = true;
    } catch (err) {
        if (signal.aborted) return;
        building = false;
        if (initialized && !collections && !$('#movieContent').hidden && err.status !== 409) {
            notify(err.message, true);
        } else {
            waiting(err.status === 404 ? 'Movie unavailable' : 'Library unavailable', err.message, () => {
                if (err.status === 409) return randomGrid ? location.reload() : location.assign(location.pathname);
                requestPick({initial: collections, next: defaultFilters()});
            });
        }
    } finally {
        if (!signal.aborted) busy(false);
    }
}

function initialize() {
    if (requested.has('scope') && requested.get('scope') !== library.scope) {
        waiting('Your library changed', 'This pick is from another media server.', () => location.assign('/'), 'Open current library');
        return;
    }
    const saved = history.state?.pick;
    const returning = history.state?.resume || performance.getEntriesByType('navigation')[0]?.type === 'back_forward';
    if (returning && !collections && !flags.widget && !requested.size && saved?.scope === library.scope &&
        saved?.id && recentIds().includes(saved.id)) {
        requestPick({initial: true, id: saved.id, next: saved.filters, source: saved.source});
    } else {
        requestPick({initial: true, id: requested.get('id')});
    }
}

function showHistory() {
    const view = panel('Recent picks');
    const {content, signal} = view;
    const ids = recentIds();
    if (!ids.length) {
        content.append(empty('No picks yet', 'Movies you open in this tab will appear here.', 'clock-rotate-left'));
        return;
    }
    loadPanel(view, async () => {
        const data = await discover({mode: 'browse', watch_status: 'all', ids, limit: 40}, signal);
        bindMovieRows(content, data.results, id => pick(id, 'history'));
        const clear = button('Clear recent picks', 'text-btn', () => {
            const restore = clearHistory();
            const updatePrevious = () => { if ($('#previousPick')) $('#previousPick').hidden = !previousId(); };
            updatePrevious();
            view.dialog.close();
            notify('Recent picks cleared', false, () => {
                restore();
                updatePrevious();
            });
        });
        content.append(clear);
    });
}

function setupSearch() {
    const dialog = $('#searchDialog');
    if (!dialog) return;
    const input = $('#movie_search');
    const list = $('#search_results');
    let searchRequest;
    const searching = busy => list.setAttribute('aria-busy', String(busy));
    async function search(offset = 0, more = null) {
        if (!dialog.open) return;
        const query = input.value.trim();
        if (!query) return;
        if (more) {
            more.disabled = true;
            more.textContent = 'Loading…';
        }
        searchRequest = new AbortController();
        const {signal} = searchRequest;
        try {
            const data = await discover({mode: 'search', query, limit: 24, offset}, signal);
            if (signal.aborted) return;
            if (!offset) {
                if (list.contains(document.activeElement)) input.focus();
                list.replaceChildren();
                dialog.scrollTop = 0;
                searching(false);
            }
            more?.remove();
            for (const movie of data.results) {
                const row = el('div', 'media-row');
                row.append(movieRow(movie, () => pick(movie.id)));
                if (flags.watch) {
                    const watch = button('Watch', 'action compact', () => showClients(movie), 'play');
                    watch.setAttribute('aria-label', 'Watch ' + movie.title);
                    row.append(watch);
                }
                list.append(row);
            }
            const next = offset + data.results.length;
            if (next === 0) list.append(empty('No matches', 'Try another title or a shorter search.', 'magnifying-glass'));
            if (data.results.length && next < data.count) {
                const load = button('Load more results', 'action compact more-results', () => search(next, load));
                list.append(load);
            }
            if (offset) list.querySelectorAll('.movie-row')[offset]?.focus({preventScroll: true});
        } catch (err) {
            if (signal.aborted) return;
            searching(false);
            if (!more) list.replaceChildren(el('p', 'error-copy', err.message));
            else {
                more.disabled = false;
                more.textContent = 'Try again';
                notify(err.message, true);
            }
        }
    }
    const delayedSearch = debounce(search);
    input.oninput = () => {
        searchRequest?.abort();
        const query = input.value.trim();
        searching(!!query);
        // Earlier results stay until the next ones arrive, so the window keeps its size.
        if (!query || !$('.movie-row', list)) {
            list.replaceChildren(el('p', 'muted', query ? 'Searching…' : 'Search all movies, including those you’ve watched.'));
        }
        delayedSearch();
    };
    dialog.onkeydown = event => {
        if (!['Enter', 'ArrowDown', 'ArrowUp'].includes(event.key) || list.getAttribute('aria-busy') === 'true') return;
        const rows = [...list.querySelectorAll('.movie-row, .more-results')];
        if (event.key === 'Enter') {
            if (event.target === input) rows[0]?.click();
            return;
        }
        const row = event.target.closest('.media-row');
        const current = rows.indexOf(row ? $('.movie-row', row) : event.target);
        if (current < 0 && event.target !== input) return;
        event.preventDefault();
        const next = current + (event.key === 'ArrowDown' ? 1 : -1);
        if (next === -1) input.focus();
        else rows[next]?.focus();
    };
    dialog.addEventListener('close', () => searchRequest?.abort());
    $('#searchButton').onclick = () => {
        dialog.showModal();
        input.value = '';
        input.oninput();
        input.focus();
    };
}

function setupShortcuts() {
    const actions = {};
    if ($('#recentButton')) actions.h = ['Recent picks', '#recentButton'];
    if (flags.filters) actions['/'] = ['Search your library', '#searchButton, #collectionQuery'];
    if (randomGrid) actions.n = ['Shuffle grid', '#shuffleGrid'];
    if (!collections) {
        if (flags.next) actions.n = ['Shuffle', '#btn_next_movie'];
        if (flags.filters) actions.f = ['Filters', '#filterButton'];
        actions.p = ['Previous pick', '#previousPick'];
        actions.s = ['Save or remove movie', '#saveButton'];
        if (flags.links) actions.t = ['Watch trailer', '#trailer_link'];
    }
    $('#shortcutsButton').onclick = () => {
        const {content} = panel('Keyboard shortcuts');
        const shortcuts = el('dl', 'shortcuts');
        for (const [key, [title]] of Object.entries({...actions, Esc: ['Close dialog']})) {
            const keycap = el('dd');
            keycap.append(el('kbd', '', key.toUpperCase()));
            shortcuts.append(el('dt', '', title), keycap);
        }
        content.append(shortcuts);
    };
    document.addEventListener('keydown', event => {
        if (event.altKey || event.ctrlKey || event.metaKey || event.repeat ||
            event.target.closest('input, textarea, select, [contenteditable]') ||
            $('dialog[open], .user-menu.active, .media-menu.active, #change-password-modal:not(.hidden), #managed-user-change-password-modal-dynamic:not(.hidden)')) return;
        const key = event.key.toLowerCase();
        if (key === '?') return $('#shortcutsButton').click();
        if (!actions[key]) return;
        const control = key === 'n' && !collections && !$('#welcome').hidden ? $('#btn_get_movie') : $(actions[key][1]);
        if (control && (!control.closest('[hidden]') || key === 'f')) {
            event.preventDefault();
            if (control.matches('input')) control.focus();
            else control.click();
        }
    });
}

if (!collections) {
    setupFeature(pick, changeFilters);
    setupFilters(() => filters, changeFilters);
    // Before the module loads, the native form carries an early pick to /?spin=1.
    $('#btn_get_movie').form.onsubmit = event => {
        event.preventDefault();
        requestPick();
    };
    $('#btn_next_movie')?.addEventListener('click', () => requestPick());
}
if (!flags.widget) {
    // A frozen page can belong to a prior login. Recheck the account and
    // fetch current library data when the browser revives that page.
    window.addEventListener('pageshow', event => {
        if (!event.persisted) return;
        if (history.state?.pick) history.replaceState({...history.state, resume: true}, '');
        location.reload();
    });
    setupShortcuts();
    setupSearch();
    // Allow switching away from a server even when its catalog is offline.
    if (flags.servers?.length > 1) {
        const picker = $('#switch_service');
        picker.replaceChildren(...flags.servers.map(server => new Option(services[server], server)));
        picker.value = flags.service || flags.servers[0];
        $('.library-footer').hidden = false;
    }
    $('#recentButton')?.addEventListener('click', showHistory);
    $('#switch_service').onchange = async event => {
        const select = event.target;
        select.disabled = true;
        try {
            await api('/switch_service?service=' + encodeURIComponent(select.value));
            if (randomGrid) location.reload();
            else location.assign(location.pathname);
        } catch (err) {
            select.value = library.service;
            select.disabled = false;
            notify(err.message, true);
        }
    };
    document.addEventListener('visibilitychange', () => { if (!document.hidden) syncTracking(); });
    document.addEventListener('saved-change', event => {
        const {id, saved} = event.detail;
        for (const item of document.querySelectorAll('[data-save]')) {
            if (item.dataset.save !== id) continue;
            const title = item.closest('.poster-card')?.querySelector('.card-title')?.textContent || $('#title')?.textContent;
            updateBookmark(item, {id, saved, title});
        }
    });
}
initialize();
