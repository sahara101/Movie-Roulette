import {
    $, api, button, card, choices, discover, el, empty, flags, icon, library, link, loadPanel, metadata,
    movieRow, moviesLabel, notify, panel, parameters, searchBox, services, thumbnail, tmdbImage,
} from './library.js';
import {departments, inDepartment, peopleFor} from './credits.js';
import {showFilmClients, trailer} from './playback.js';

export function renderLinks(root, movie) {
    if (!root || !flags.links) return;
    root.replaceChildren();
    const urls = {
        tmdb: movie.tmdb_url || (movie.tmdb_id && 'https://www.themoviedb.org/movie/' + movie.tmdb_id),
        imdb: movie.imdb_url || (movie.imdb_id && 'https://www.imdb.com/title/' + movie.imdb_id),
        simkl: movie.tracking_provider === 'simkl' && movie.tracking_url,
        watchlo: movie.tracking_provider === 'watchlo' && movie.tracking_url,
        trakt: !['simkl', 'watchlo'].includes(movie.tracking_provider) && (movie.tracking_url || movie.trakt_url ||
            (movie.tmdb_id && 'https://trakt.tv/search/tmdb/' + movie.tmdb_id + '?id_type=movie')),
    };
    for (const [site, name] of [['tmdb', 'TMDb'], ['imdb', 'IMDb'], ['trakt', 'Trakt'], ['simkl', 'SIMKL'], ['watchlo', 'Watchlo']]) {
        if (!urls[site] || !/^(https?:\/\/|\/watchlo\/)/i.test(urls[site])) continue;
        const anchor = link('', urls[site]);
        anchor.title = 'Open on ' + name;
        const image = el('img');
        image.src = '/static/logos/' + site + (site === 'watchlo' ? '_logo.png' : '_logo.svg');
        image.alt = name;
        anchor.append(image);
        root.append(anchor);
    }
}

export function renderCredits(movie, credits = $('#credits'), detail = false, openPerson = filmography) {
    if (!credits) return;
    credits.replaceChildren();
    for (const [type, label] of [['director', 'Director'], ['writer', 'Writer'], ['actor', 'Cast']]) {
        if (detail && type === 'writer') continue;
        let people = peopleFor(movie, type);
        if (detail && type === 'director') people = people.filter(person => person.primary);
        if (!people.length) continue;
        const row = el('div');
        const names = el('dd');
        const limit = type === 'actor' ? (detail ? 5 : 3) : 2;
        const visible = people.slice(0, limit);
        visible.forEach((person, i) => {
            const name = button(person.name, '', () => openPerson(person, type));
            if (person.roles.size) name.title = [...person.roles].join(', ');
            if (i < visible.length - 1) name.className = 'with-comma';
            names.append(name, ' ');
        });
        if (people.length > limit) {
            const more = button('+' + (people.length - limit), 'extra',
                event => showPeople(people, type, label, event.currentTarget));
            more.setAttribute('aria-label', 'View all ' + (type === 'actor' ? 'cast' : label.toLowerCase() + 's'));
            names.append(more);
        }
        const department = departments[type];
        const heading = department && people.some(person => person.roles.size && !person.primary)
            ? department.label : department && people.length > 1 ? label + 's' : label;
        row.append(el('dt', '', heading), names);
        credits.append(row);
    }
}

function showPeople(people, type, label, opener) {
    // Discover and films opened from results occupy the first page in Book.
    // Collection films and the filmography detail pane occupy the second.
    const fromSecondPane = opener.closest('.credit-detail, .movie-panel:not(.from-results)');
    const {content} = panel(type === 'actor' ? label : label + 's',
        fromSecondPane ? 'people-panel from-second-pane' : 'people-panel');
    const field = searchBox(type === 'actor' ? 'Search names or characters' : 'Search names or roles');
    const list = el('div', 'row-list');
    const input = $('input', field);
    function render() {
        const term = input.value.toLowerCase().trim();
        const matches = people.filter(person => [person.name, ...person.roles].join(' ').toLowerCase().includes(term));
        list.replaceChildren(...matches.map(person => {
            const row = movieRow({title: person.name, profile_path: person.profile_path},
                () => filmography(person, type), [...person.roles].join(', '));
            $('.mini-art', row).classList.add('avatar');
            return row;
        }));
        if (!matches.length) list.append(el('p', 'empty', 'No matching names.'));
    }
    input.oninput = render;
    content.append(field, list);
    render();
    input.focus();
}

export async function requestStatus() {
    const info = await api('/api/requests/status').catch(() => null);
    return info?.available ? {seerr: 'Seerr', ombi: 'Ombi'}[info.service] : null;
}

// A movie can appear in the search grid, a collection and its details at once.
// Share pending checks and submissions so those controls stay in sync.
const requestStates = new Map();
export const requestState = id => requestStates.get(String(id));
const requestLabels = {
    checking: 'Checking…', sending: 'Requesting…', requested: 'Requested', available: 'Available',
    unverified: 'Check again',
};

function renderRequest(control, state) {
    control.textContent = requestLabels[state] || 'Request';
    if (!control.classList.contains('compact')) {
        const glyph = {checking: 'clock', sending: 'clock', requested: 'check', available: 'check', unverified: 'rotate'};
        control.prepend(icon(glyph[state] || 'plus'));
    }
    control.disabled = Boolean(state) && state !== 'unverified';
    control.title = state === 'unverified' ? 'Couldn’t check the request status. Try again.'
        : state ? control.textContent : 'Request through ' + control.dataset.requestProvider;
    if (control.dataset.requestTitle) {
        control.setAttribute('aria-label', control.textContent + ' ' + control.dataset.requestTitle);
    }
}

function setRequestState(movieId, state) {
    const key = String(movieId);
    if (state) requestStates.set(key, state);
    else requestStates.delete(key);
    document.querySelectorAll('[data-request]').forEach(control => {
        if (control.dataset.request !== key) return;
        renderRequest(control, state);
        control.dispatchEvent(new Event('requestchange', {bubbles: true}));
    });
    document.dispatchEvent(new CustomEvent('request-state', {detail: {id: key, state}}));
}

export async function requestMovie(movie, service) {
    if (requestState(movie.id)) throw new Error('Check the current request status before sending this movie.');
    setRequestState(movie.id, 'sending');
    try {
        await api('/api/request_movie', {body: {
            movie_id: movie.id, scope: library.scope, service: service.toLowerCase(),
            title: movie.title, poster_path: movie.poster_path,
        }});
    } catch (error) {
        setRequestState(movie.id, null);
        throw error;
    }
    setRequestState(movie.id, 'requested');
    document.dispatchEvent(new CustomEvent('movie-requested'));
}

export async function checkRequest(movieId) {
    setRequestState(movieId, 'checking');
    try {
        const result = await api('/api/requests/media/' + movieId);
        const status = result?.mediaInfo;
        if (status?.available || status?.status === 5) setRequestState(movieId, 'available');
        else if (status?.requested || [2, 3, 4].includes(status?.status)) setRequestState(movieId, 'requested');
        else setRequestState(movieId, null);
    } catch {
        // A failed lookup gives no evidence that the movie is safe to submit in bulk.
        setRequestState(movieId, 'unverified');
    }
}

export function movieAction(movie, service, {checkStatus = false, includeTitle = false, compact = true} = {}) {
    const style = compact ? 'action compact' : 'action';
    if (movie.library_id || movie.in_library) {
        return flags.watch ? button(movie.is_watched || movie.watched ? 'Rewatch' : 'Watch', style,
            () => showFilmClients(movie), 'play') : null;
    }
    if (movie.is_requested && !requestState(movie.id)) requestStates.set(String(movie.id), 'requested');
    if (movie.is_available && !requestState(movie.id)) requestStates.set(String(movie.id), 'available');
    if (!service && !movie.is_requested && !movie.is_available) return null;
    const control = button('Request', style, async () => {
        if (requestStates.get(String(movie.id)) === 'unverified') return checkRequest(movie.id);
        try {
            await requestMovie(movie, service);
            notify('Requested through ' + service);
        } catch (err) {
            notify(err.message, true);
        }
    });
    control.dataset.request = movie.id;
    control.dataset.requestProvider = service;
    if (includeTitle) control.dataset.requestTitle = movie.title;
    if (checkStatus && !requestStates.has(String(movie.id))) checkRequest(movie.id);
    renderRequest(control, requestStates.get(String(movie.id)));
    return control;
}

// Large filmographies can contain hundreds of credits. Only check request status
// as cards come into view. Refine or reorder the results without polling again.
function filmographyChecks(grid, signal) {
    const checked = new Set();
    const observer = new IntersectionObserver(entries => {
        for (const {target, isIntersecting} of entries) {
            if (!isIntersecting || !target.isConnected || signal.aborted) continue;
            observer.unobserve(target);
            const key = target.dataset.request;
            if (requestStates.has(key) || checked.has(key)) continue;
            checked.add(key);
            checkRequest(key);
        }
    });
    signal.addEventListener('abort', () => observer.disconnect(), {once: true});
    return () => {
        observer.disconnect();
        for (const control of grid.querySelectorAll('[data-request]')) {
            const key = control.dataset.request;
            if (checked.has(key) || requestStates.has(key)) continue;
            renderRequest(control, 'checking');
            observer.observe(control);
        }
    };
}

function filmography(person, type) {
    const view = panel(person.name, 'wide filmography');
    const {content, signal} = view;
    loadPanel(view, async () => {
        let id = person.id;
        if (!id) {
            const match = await api('/api/search_person?' + parameters({name: person.name}), {signal});
            id = match.id;
        }
        const [profile, service] = await Promise.all([api('/api/library/person/' + id, {signal}), requestStatus()]);
        if (signal.aborted) return;
        const list = el('div', 'credit-list');
        const inspector = personInspector(view, list, {...profile, name: profile.name || person.name}, service);
        const tools = el('div', 'browse-tools');
        const field = searchBox('Search filmography');
        const sort = choices('Sort filmography', [['new', 'Newest first'], ['old', 'Oldest first'], ['high', 'Highest rated'], ['low', 'Lowest rated'], ['title', 'Title A–Z']]);
        const availability = choices('Availability', [['all', 'All movies'], ['owned', 'In library'], ['missing', 'Outside library']]);
        const status = choices('Watch status', [['all', 'Any status'], ['watched', 'Watched'], ['unwatched', 'Unwatched']]);
        const role = choices('Role', [['actor', 'Acting'], ['director', 'Directing'], ['writer', 'Writing']]);
        role.value = type;
        const toggle = button('', 'action credit-filters', () => {
            toggle.setAttribute('aria-expanded', String(toggle.getAttribute('aria-expanded') !== 'true'));
        }, 'sliders');
        const roleLabel = el('span');
        toggle.append(roleLabel);
        toggle.setAttribute('aria-expanded', 'false');
        tools.append(field, toggle, role, sort, availability, status);
        const grid = el('div', 'poster-grid');
        const checkVisible = filmographyChecks(grid, signal);
        const count = el('div', 'muted credit-count');
        count.setAttribute('role', 'status');
        const more = button('Show more', 'action compact', () => render(limit + 30));
        const actions = el('div', 'actions');
        actions.append(more);
        let limit = 30;
        const availabilityFilters = {
            all: () => true,
            owned: movie => !!movie.library_id,
            missing: movie => !movie.library_id,
        };
        const statusFilters = {
            all: () => true,
            watched: movie => movie.watched,
            unwatched: movie => !movie.watched,
        };
        function counts(select, filters, movies) {
            for (const option of select.options) {
                const total = movies.filter(filters[option.value]).length;
                option.label = option.text + ' (' + total.toLocaleString() + ')';
            }
        }
        function render(size = 30) {
            limit = size;
            const credits = profile.credits?.[role.value === 'actor' ? 'cast' : 'crew'] || [];
            const term = $('input', field).value.trim().toLowerCase();
            const movies = new Map();
            for (const film of credits) {
                if (!film.title || !inDepartment(film, role.value)) continue;
                if (!movies.has(film.id)) movies.set(film.id, {...film, roles: new Set()});
                if (film.job || film.character) movies.get(film.id).roles.add(film.job || film.character);
            }
            const matches = [...movies.values()].filter(film =>
                !term || [film.title, ...film.roles].join(' ').toLowerCase().includes(term));
            const available = matches.filter(availabilityFilters[availability.value]);
            // Each filter shows the result size if changed, including the other active filter.
            counts(availability, availabilityFilters, matches.filter(statusFilters[status.value]));
            counts(status, statusFilters, available);
            const sorted = available.filter(statusFilters[status.value]).sort((a, b) => {
                if (sort.value === 'title') return a.title.localeCompare(b.title);
                if (['high', 'low'].includes(sort.value)) return (a.vote_average - b.vote_average) * (sort.value === 'low' ? 1 : -1);
                return (a.release_date || '').localeCompare(b.release_date || '') * (sort.value === 'old' ? 1 : -1);
            });
            roleLabel.textContent = role.selectedOptions[0].textContent;
            const filtered = [sort, availability, status].some(select => select.selectedIndex > 0);
            toggle.classList.toggle('has-filter', filtered);
            toggle.setAttribute('aria-label', 'Filmography filters, ' + roleLabel.textContent + (filtered ? ', filtered' : ''));
            count.textContent = moviesLabel(sorted.length);
            grid.replaceChildren();
            const visible = sorted.slice(0, limit);
            for (const film of visible) {
                const subtitle = [film.release_date?.slice(0, 4), [...film.roles].join(', ')].filter(Boolean).join(' · ');
                const item = card(film, event => inspector.showFilm(film, event.currentTarget), subtitle);
                inspector.mark(film, $('.poster-link', item));
                if (film.library_id) $('.poster-art', item).append(el('span', 'availability', services[library.service]));
                const action = movieAction(film, service, {includeTitle: true});
                if (action) item.append(action);
                grid.append(item);
            }
            if (inspector.current && !visible.some(film => film.id === inspector.current.id)) inspector.reset();
            if (!sorted.length) grid.append(el('p', 'muted no-credits', matches.length || term
                ? 'No films match these filters.' : 'No credits listed for this role.'));
            checkVisible();
            more.hidden = limit >= sorted.length;
        }
        tools.oninput = () => render();
        list.append(tools, count, grid, actions);
        render();
    });
}

function biography(profile) {
    const layout = el('article', 'detail-layout person-profile');
    const info = el('div', 'person-info');
    if (profile.known_for_department) info.append(el('p', 'highlight', profile.known_for_department));
    info.append(el('h3', '', profile.name));
    if (profile.birthday) {
        const born = new Date(profile.birthday + 'T00:00:00Z');
        const date = Number.isNaN(born.getTime()) ? profile.birthday
            : born.toLocaleDateString(undefined, {dateStyle: 'long', timeZone: 'UTC'});
        info.append(el('p', 'muted', date));
    }
    if (profile.place_of_birth) info.append(el('p', 'muted', profile.place_of_birth));
    if (flags.links) {
        const links = el('div', 'external-links');
        links.append(link('TMDb', 'https://www.themoviedb.org/person/' + profile.id));
        if (profile.imdb_id) links.append(link('IMDb', 'https://www.imdb.com/name/' + profile.imdb_id));
        info.append(links);
    }
    layout.append(thumbnail({title: profile.name, profile_path: profile.profile_path}), info,
        el('p', 'copy', profile.biography || 'No biography available.'));
    return layout;
}

// Keep the results and the selected credit in one modal so both halves are
// interactive. A second showModal() would make the filmography inert.
function personInspector(view, list, profile, service) {
    const {dialog, content, signal, heading} = view;
    const splitView = () => !!document.documentElement.dataset.duo;
    const intro = button('About ' + profile.name, 'text-btn media-row', () => {
        opener = intro;
        about = true;
        layout();
        back.focus({preventScroll: true});
    });
    intro.prepend(thumbnail({title: profile.name, profile_path: profile.profile_path}, 'mini-art avatar'));
    const detail = el('section', 'credit-detail');
    const head = el('div', 'credit-head');
    const back = button('', 'text-btn', () => reset(true), 'arrow-left');
    const backLabel = el('span');
    back.append(backLabel);
    const title = el('h3', 'credit-title');
    title.setAttribute('aria-live', 'polite');
    const body = el('div', 'credit-body');
    body.tabIndex = 0;
    head.append(back, title);
    detail.append(head, body);
    list.append(intro);
    content.replaceChildren(list, detail);
    dialog.classList.add('credit-browser');

    let active;
    let opener;
    let request;
    let about = false;
    let singleDetail = false;
    let wasSplit = splitView();
    let listPosition = 0;

    // The list scrolls inside its own pane in a split and inside the dialog
    // elsewhere. By the time screen-layout fires the old scroller can be flat.
    function rememberList() {
        if (!singleDetail && wasSplit === splitView()) listPosition = (wasSplit ? list : dialog).scrollTop;
    }
    list.addEventListener('scroll', rememberList);
    dialog.addEventListener('scroll', rememberList);

    function layout() {
        const split = splitView();
        if (split) about = false;
        const showDetail = split || about || !!active;
        const nextSingle = !split && showDetail;
        const restoreList = !nextSingle && (singleDetail || wasSplit !== split);
        if (nextSingle && !singleDetail) rememberList();
        intro.hidden = split;
        list.hidden = nextSingle;
        detail.hidden = !showDetail;
        dialog.classList.toggle('credit-single', nextSingle);
        if (nextSingle && !singleDetail) dialog.scrollTop = 0;
        singleDetail = nextSingle;
        wasSplit = split;
        heading.textContent = split ? 'Filmography' : active?.title || profile.name;
        dialog.setAttribute('aria-label', nextSingle && active ? active.title : profile.name);
        back.hidden = split && !active;
        backLabel.textContent = split ? 'About ' + profile.name : 'Filmography';
        back.title = backLabel.textContent;
        back.setAttribute('aria-label', backLabel.textContent);
        title.textContent = active ? active.title : 'Biography';
        title.hidden = !split;
        detail.setAttribute('aria-label', active?.title || 'About ' + profile.name);
        if (showDetail && !active && !body.childElementCount) body.append(biography(profile));
        if (restoreList || (split && opener)) {
            const scroller = split ? list : dialog;
            if (restoreList) scroller.scrollTop = listPosition;
            // A different number of poster columns can move the selected film.
            if (opener?.isConnected && !opener.hidden) {
                const item = opener.getBoundingClientRect();
                const pane = scroller.getBoundingClientRect();
                const top = split ? pane.top : heading.parentElement.getBoundingClientRect().bottom;
                const middle = item.top + item.height / 2;
                if (middle < top || middle > pane.bottom) {
                    opener.scrollIntoView({block: 'nearest', behavior: 'instant'});
                }
            }
        }
    }

    function mark(film, control) {
        if (!active || film.id !== active.id) return;
        opener = control;
        control.setAttribute('aria-current', 'true');
    }

    function reset(restoreFocus = false) {
        request?.abort();
        active = null;
        about = false;
        opener?.removeAttribute('aria-current');
        body.replaceChildren();
        layout();
        body.scrollTop = 0;
        if (restoreFocus) opener?.focus({preventScroll: true});
        opener = null;
    }

    function showFilm(film, control) {
        if (active?.id === film.id) return;
        request?.abort();
        rememberList();
        request = new AbortController();
        opener?.removeAttribute('aria-current');
        active = film;
        mark(film, control);
        layout();
        const target = el('div', 'credit-movie');
        body.replaceChildren(target);
        body.scrollTop = 0;
        // A tap on Safari need not focus buttons. Moving focus off the
        // search field also lets the keyboard yield the lower pane.
        (splitView() ? control : back).focus({preventScroll: true});
        loadMovieDetails({content: target, signal: request.signal}, film, service, (person, type) => {
            // Tapping the current person's name should not open a second
            // copy of their filmography over the first.
            if (person.id && String(profile.id) === String(person.id)) reset(true);
            else filmography(person, type);
        });
    }

    dialog.addEventListener('cancel', event => {
        if (!active && !about) return;
        event.preventDefault();
        reset(true);
    });
    signal.addEventListener('abort', () => request?.abort(), {once: true});
    window.addEventListener('screen-layout', layout, {signal});
    layout();
    return {get current() { return active; }, showFilm, mark, reset};
}

// The list is visible across a fold and temporarily covered on a phone.
// Keep the selection in view so closing the film returns to its poster.
function pairWithSeries(dialog, selected) {
    const modal = selected.closest('dialog');
    const cards = [...modal.querySelectorAll('.modal-movie-card, .media-row')];
    const position = cards.indexOf(selected);
    if (position < 0) return;
    const showSelection = () => selected.scrollIntoView({block: 'nearest', behavior: 'instant'});
    selected.classList.add('previewing');
    dialog.classList.add('series-movie');
    showSelection();
    window.addEventListener('screen-layout', showSelection);
    dialog.addEventListener('close', () => {
        window.removeEventListener('screen-layout', showSelection);
        selected.classList.remove('previewing');
    }, {once: true});
    if (cards.length < 2) return;
    const pager = el('div', 'series-pager');
    function step(index, label, icon) {
        const next = cards[index]?.querySelector('.card_left, .movie-row');
        const control = button('', 'icon-btn', () => {
            dialog.addEventListener('close', () => {
                if (modal.open && next?.isConnected) next.click();
            }, {once: true});
            dialog.close();
        }, icon);
        control.setAttribute('aria-label', label);
        control.title = label;
        control.disabled = !next;
        return control;
    }
    pager.append(step(position - 1, 'Previous film in collection', 'chevron-left'),
        el('span', '', (position + 1) + ' / ' + cards.length),
        step(position + 1, 'Next film in collection', 'chevron-right'));
    dialog.querySelector('.panel-head h2').after(pager);
}

export function movieDetails(film, service, {fromResults = false, seriesCard} = {}) {
    const view = panel(film.title, 'wide movie-panel' + (fromResults ? ' from-results' : ''));
    if (seriesCard && document.documentElement.hasAttribute('data-pwa-layout')) {
        pairWithSeries(view.dialog, seriesCard);
    }
    loadMovieDetails(view, film, service);
    return view.dialog;
}

function loadMovieDetails(view, film, service, openPerson) {
    const {content, signal} = view;
    loadPanel(view, async () => {
        const hasId = /^[1-9]\d*$/.test(film.id);
        let data;
        if (hasId) {
            try {
                data = await api('/api/library/movie/' + film.id, {signal});
            } catch (error) {
                // A local film can still be played when its extra metadata is missing.
                if (error.status !== 404 || !(film.library_id || film.in_library)) throw error;
            }
        }
        let local = film;
        if (!data && film.library_id) {
            const result = await discover({mode: 'spin', id: film.library_id, watch_status: 'all'}, signal);
            local = result.movie || film;
        }
        const provider = await service;
        if (signal.aborted) return;
        const movie = {...local, ...data, title: data?.title || film.title, tmdb_id: hasId ? film.id : null,
            year: (data?.release_date || film.release_date)?.slice(0, 4) || local.year,
            contentRating: data?.certification || local.contentRating,
            poster_path: data?.poster_path || film.poster_path,
            duration_hours: data?.runtime ? Math.floor(data.runtime / 60) : local.duration_hours,
            duration_minutes: data?.runtime ? data.runtime % 60 : local.duration_minutes};
        const info = el('div', 'film-info');
        const facts = el('div', 'film-meta');
        const ratings = el('p', 'highlight', movie.vote_average ? 'TMDb ' + movie.vote_average.toFixed(1) + '/10' : '');
        if (hasId) api('/api/movie_ratings/' + film.id, {signal}).then(result => {
            if (result.tracking_rating) {
                const label = result.tracking_provider === 'simkl' ? 'SIMKL' : result.tracking_rating_label;
                ratings.append((ratings.textContent ? ' · ' : '') + label + ' ' + result.tracking_rating + '%');
            }
        }).catch(() => {});
        const credits = el('dl', 'credits');
        renderCredits(movie, credits, true, openPerson);
        const genres = movie.genres?.map(g => typeof g === 'string' ? g : g.name);
        facts.append(el('div', 'facts', metadata(movie)), el('p', 'muted', genres?.join(' · ')), ratings);
        info.append(facts, credits, el('p', 'copy', movie.overview || local.description || film.overview || 'No synopsis available.'));
        const actions = el('div', 'actions');
        const action = movieAction(film, provider, {checkStatus: true, compact: false});
        if (action) actions.append(action);
        if (!film.library_id && !film.in_library && !film.in_progress && !film.is_requested && !film.is_available && !provider && flags.canConfigure) {
            const setup = el('a', 'action', 'Set up requests');
            setup.href = '/settings#requests';
            actions.append(setup);
        }
        if (flags.links) actions.append(button('Trailer', 'action', () => trailer(movie), 'film'));
        const links = el('div', 'external-links');
        renderLinks(links, movie);
        info.append(actions, links);
        const layout = el('div', 'detail-layout film-detail');
        const backdropUrl = tmdbImage(movie.backdrop_path, matchMedia('(max-width: 700px)').matches ? 'w780' : 'w1280') || movie.background;
        if (backdropUrl) {
            const image = el('img', 'detail-backdrop');
            image.alt = '';
            image.onerror = () => image.remove();
            image.src = backdropUrl;
            layout.append(image);
        }
        layout.append(thumbnail(movie), info);
        content.replaceChildren(layout);
    });
}

export function collectionProgress(parts, currentId) {
    // Match the original collection warning. An earlier title missing from the
    // library counts once, and a play on the active tracker counts as watched.
    const index = parts.findIndex(movie => String(movie.id) === String(currentId));
    const seen = movie => movie.watched || movie.tracking_watched;
    const earlier = parts.slice(0, Math.max(0, index)).filter(movie => movie.released);
    const unwatched = earlier.filter(movie => !seen(movie));
    const missing = parts.filter((movie, i) => i !== index && !movie.library_id && !seen(movie));
    const otherMissing = missing.filter(movie => !unwatched.includes(movie));
    const count = unwatched.length + otherMissing.length;
    const summary = [];
    if (unwatched.length) {
        summary.push(unwatched.length + ' earlier unwatched ' + (unwatched.length === 1 ? 'movie' : 'movies'));
    }
    if (otherMissing.length) {
        summary.push(unwatched.length ? otherMissing.length + ' more missing' : moviesLabel(otherMissing.length) + ' missing from your library');
    }
    return {index, earlier, unwatched, missing, count, summary: summary.join(' · ')};
}

// Both collection views already have the films in release order. The
// overview can appear immediately, without looking up an individual film.
export function seriesOverview(collection, parts, watched = film => film.watched || film.tracking_watched) {
    const seen = parts.filter(watched).length;
    const years = parts.map(film => film.release_date?.slice(0, 4)).filter(year => /^\d{4}$/.test(year));
    const range = [...new Set([years[0], years.at(-1)])].join('–');
    const overview = el('div', 'series-overview');
    const copy = el('div', 'series-copy');
    copy.append(el('p', 'muted', [moviesLabel(parts.length), range].filter(Boolean).join(' · ')));
    if (collection.overview) {
        copy.append(el('p', 'copy', collection.overview));
    } else if (parts.length) {
        const next = parts.find(film => (film.library_id || film.in_library) && !watched(film));
        copy.append(el('p', 'muted', next ? 'Next in your library' : 'First in the collection'),
            el('p', 'series-title', (next || parts[0]).title));
    }
    const progress = el('progress');
    progress.max = parts.length || 1;
    progress.value = seen;
    progress.setAttribute('aria-label', 'Collection watched');
    copy.append(el('strong', '', seen + ' of ' + parts.length + ' watched'), progress);
    const art = collection.poster_path || parts.find(film => film.poster_path)?.poster_path;
    overview.append(thumbnail({title: collection.name, poster_path: art}), copy);
    return overview;
}

export async function showCollection(collection, progress) {
    const {name, parts} = collection;
    const {content, signal, dialog} = panel(name, 'collection-panel');
    const guide = el('div', 'series-bottom');
    const list = el('div', 'series-parts');
    guide.append(seriesOverview(collection, parts));
    content.append(guide, list);
    const {index, earlier, unwatched, missing} = progress;
    const first = unwatched.find(movie => movie.library_id);
    const summary = [];
    if (unwatched.length) summary.push(unwatched.length + ' earlier ' + (unwatched.length === 1 ? 'movie is' : 'movies are') + ' unwatched.');
    if (missing.length) summary.push(moviesLabel(missing.length) + (missing.length === 1 ? ' is' : ' are') + ' missing from your library.');
    if (summary.length) guide.append(el('p', 'collection-summary', summary.join(' ')));
    const actions = el('div', 'collection-actions');
    if (first && flags.watch) {
        const watch = button('Watch previous movie', 'action primary compact',
            () => showFilmClients(first), 'play');
        watch.title = first.title;
        watch.id = 'watch_collection_movie';
        actions.append(watch);
    }
    guide.append(actions);
    const service = await requestStatus();
    if (signal.aborted) return;
    const provider = {simkl: 'SIMKL', trakt: 'Trakt', watchlo: 'Watchlo'}[flags.tracking];
    for (const [i, film] of parts.entries()) {
        if (i === 0 && earlier.length) list.append(el('h3', 'collection-group', 'Earlier movies'));
        if (i === index && earlier.length) list.append(el('h3', 'collection-group', 'Your pick and later movies'));
        const row = el('div', 'media-row');
        const status = i === index ? 'Current pick' : film.tracking_watched && provider ? 'Watched on ' + provider :
            film.watched || film.tracking_watched ? 'Watched' : film.library_id ? 'Unwatched' : 'Outside library';
        if (i === index) row.setAttribute('aria-current', 'true');
        row.append(movieRow(film, event => {
            event.currentTarget.focus({preventScroll: true});
            movieDetails(film, service, {seriesCard: row});
        }, [film.release_date?.slice(0, 4), status].filter(Boolean).join(' · ')));
        const action = movieAction(film, service, {checkStatus: true});
        if (action) row.append(action);
        list.append(row);
    }
    if (service && missing.length) addBatchAction(content, actions, missing, earlier, service);
    else if (missing.length && flags.canConfigure) {
        const setup = el('a', 'action compact', 'Set up requests');
        setup.href = '/settings#requests';
        actions.append(setup);
    }
    content.append(button('Dismiss', 'action compact collection-dismiss', () => dialog.close()));
}

function addBatchAction(content, actions, missing, earlier, service) {
    const state = movie => requestStates.get(String(movie.id));
    const eligible = () => missing.filter(movie => !state(movie));
    const batch = button('', 'action compact', confirmRequests);
    batch.id = 'request_collection_movies';
    let running = false;

    function update() {
        const waiting = missing.some(movie => ['checking', 'sending'].includes(state(movie)));
        const candidates = eligible();
        const count = candidates.length;
        const previous = candidates.every(movie => earlier.includes(movie)) ? 'earlier ' : '';
        batch.hidden = !running && !waiting && !count;
        batch.disabled = running || waiting || !count;
        batch.textContent = running ? 'Requesting…' : waiting ? 'Checking requests…'
            : 'Request missing ' + previous + (count === 1 ? 'movie' : 'movies') + ' (' + count + ')';
    }

    function confirmRequests() {
        const selected = eligible();
        const confirm = panel('Request ' + moviesLabel(selected.length) + '?');
        confirm.content.append(el('p', 'copy', selected.map(movie => movie.title).join('\n')));
        const controls = el('div', 'actions');
        controls.append(button('Cancel', 'action', () => confirm.dialog.close()),
            button('Request with ' + service, 'action primary', async () => {
                confirm.dialog.close();
                running = true;
                update();
                let sent = 0, failed = 0;
                for (const movie of selected) {
                    if (state(movie)) continue;
                    try {
                        await requestMovie(movie, service);
                        sent++;
                    } catch { failed++; }
                }
                running = false;
                update();
                const summary = sent + (sent === 1 ? ' request sent' : ' requests sent');
                notify(failed ? summary + '. ' + failed + ' failed. Try those again.' : summary, !!failed);
            }));
        confirm.content.append(controls);
    }

    content.addEventListener('requestchange', update);
    actions.append(batch);
    update();
}
