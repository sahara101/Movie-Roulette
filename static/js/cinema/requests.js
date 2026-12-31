import {$, api, card, el, flags, library, moviesLabel, parameters, services} from './library.js';
import {movieAction, movieDetails} from './details.js';

const query = $('#requestQuery');
const results = $('#requestGrid');
const hint = $('#requestHint');
const header = $('#requestCount');
const clear = $('#clearQuery');
const more = $('#requestMore');
const service = requestStatus();
const historyPanel = $('#recentRequests');
const historyGrid = $('#recentGrid');
const recentIds = new Set();
let historyLoad;
let active;
let term = '';
let currentPage = 0;
const seen = new Set();

async function requestStatus() {
    const status = $('#requestProvider');
    try {
        const data = await api('/api/requests/status');
        const name = data?.available && {seerr: 'Seerr', ombi: 'Ombi'}[data.service];
        status.dataset.screenDetail = name || 'Search only';
        if (name) {
            status.textContent = 'Request a movie for ' + services[library.service] + ' through ' + name + '.';
            return name;
        }
        status.textContent = flags.canConfigure
            ? 'Connect Seerr or Ombi to request movies. You can search before connecting.'
            : 'Ask your administrator to connect Seerr or Ombi to accept movie requests.';
        if ($('#requestSettings')) $('#requestSettings').textContent = 'Set up requests';
    } catch (error) {
        status.dataset.screenDetail = 'Unavailable';
        status.textContent = error.message;
    }
    return null;
}

function showHistory() {
    historyPanel.hidden = Boolean(term) || !historyGrid.childElementCount;
    $('#requestResults').hidden = !historyPanel.hidden;
}

async function refreshHistory() {
    historyLoad?.abort();
    historyLoad = new AbortController();
    const {signal} = historyLoad;
    const [response, provider] = await Promise.all([
        api('/api/requests/recent', {signal}).catch(() => null), service,
    ]);
    if (signal.aborted || !Array.isArray(response?.movies)) return;
    recentIds.clear();
    historyGrid.replaceChildren(...response.movies.map(movie => {
        recentIds.add(String(movie.id));
        const name = movie.provider === 'ombi' ? 'Ombi' : 'Seerr';
        const date = new Date(movie.requested_at * 1000).toLocaleDateString(undefined, {month: 'short', day: 'numeric'});
        return card(movie, () => movieDetails(movie, provider, {fromResults: true}), name + ' · ' + date);
    }));
    showHistory();
}

document.addEventListener('movie-requested', refreshHistory);
const initialHistory = refreshHistory();

function reset() {
    active?.abort();
    active = null;
    query.value = term = '';
    currentPage = 0;
    seen.clear();
    results.replaceChildren();
    results.removeAttribute('aria-busy');
    clear.hidden = more.hidden = true;
    header.textContent = 'Find a movie';
    hint.textContent = 'Search TMDb to check what’s in your library and see movie details.';
    hint.hidden = false;
    showHistory();
    query.focus();
}

async function search(title, page = 1) {
    if (!title) return reset();
    active?.abort();
    active = new AbortController();
    const {signal} = active;
    if (page === 1) {
        term = title;
        showHistory();
        seen.clear();
        results.replaceChildren();
        $('#requestResults').scrollTop = 0;
        header.textContent = 'Searching…';
    }
    results.setAttribute('aria-busy', 'true');
    hint.hidden = more.hidden = true;
    clear.hidden = false;
    try {
        const [response, provider] = await Promise.all([
            api('/api/requests/search?' + parameters({query: title, page}), {signal}), service, initialHistory,
        ]);
        if (signal.aborted) return;
        for (const film of response.movies) {
            if (seen.has(film.id)) continue;
            seen.add(film.id);
            const year = film.release_date?.slice(0, 4);
            const label = film.library_id ? 'In library' : film.watched ? 'Watched' : '';
            const entry = card(film, () => movieDetails(film, provider, {fromResults: true}), [year, label].filter(Boolean).join(' · '));
            if (film.library_id) $('.poster-art', entry).append(el('span', 'availability', services[library.service]));
            // A past submission may have been cancelled. Only check search
            // matches with a request on record, never the entire result page.
            const action = movieAction(film, provider, {
                checkStatus: recentIds.has(String(film.id)), includeTitle: true,
            });
            if (action) {
                if (film.library_id) action.setAttribute('aria-label', 'Watch ' + film.title);
                entry.append(action);
            }
            results.append(entry);
        }
        currentPage = response.page;
        header.textContent = (seen.size ? moviesLabel(response.total_results) : 'No matches') + ' for “' + term + '”';
        hint.hidden = seen.size > 0;
        hint.textContent = 'Try a shorter title or a different spelling.';
        more.hidden = response.page >= response.total_pages;
        more.textContent = 'Show more movies';
    } catch (error) {
        if (signal.aborted) return;
        if (page === 1) header.textContent = 'Search unavailable';
        hint.textContent = error.message;
        hint.hidden = more.hidden = false;
        more.textContent = 'Try again';
        currentPage = page - 1;
    } finally {
        if (!signal.aborted) results.removeAttribute('aria-busy');
    }
}

$('#requestForm').onsubmit = event => {
    event.preventDefault();
    search(query.value.trim());
};
more.onclick = () => search(term, currentPage + 1);
clear.onclick = reset;
query.oninput = () => { if (!query.value) reset(); };
window.addEventListener('pageshow', event => { if (event.persisted) location.reload(); });
