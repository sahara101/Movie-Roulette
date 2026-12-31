import {
    $, api, button, calm, duration, el, flags, icon, library, libraryCard, localTime, moviesLabel, previousId,
    remember, services, toggleSaved, updateBookmark, tmdbImage,
} from './library.js';
import {collectionProgress, renderCredits, renderLinks, showCollection} from './details.js';
import {showClients, trailer} from './playback.js';
import {defaultFilters, showFilters} from './filters.js';

let current;
let metadataRequest;
let backgroundRequest;
let selection;
let filtersChanged;
let updatingDescription = false;

function loadBackground(url, soft = false) {
    const stage = $('#artwork');
    const image = new Image();
    backgroundRequest = image;
    image.alt = '';
    if (soft) image.className = 'soft-cover';
    image.onload = () => {
        if (image === backgroundRequest) stage.replaceChildren(image);
    };
    image.onerror = () => {
        if (image === backgroundRequest && !soft && current?.poster) loadBackground(current.poster, true);
    };
    if (url) image.src = url;
}

function updateTitle(movie) {
    const title = $('#title');
    title.textContent = movie.title;
    title.classList.toggle('long', movie.title.length > 29);
    title.classList.remove('sr-only');
    const logo = $('#movie-logo-img');
    if (!logo) return;
    logo.hidden = true;
    logo.removeAttribute('src');
    if (!movie.logo) return;
    logo.onload = () => {
        if (movie !== current) return;
        title.classList.add('sr-only');
        logo.hidden = false;
    };
    logo.src = tmdbImage(movie.logo, 'w500');
}

function updateFinishTime() {
    const estimate = $('#finishEstimate');
    if (!current || !estimate || document.hidden) return;
    const minutes = (Number(current.duration_hours) || 0) * 60 + (Number(current.duration_minutes) || 0);
    const date = new Date(Date.now() + minutes * 60000);
    estimate.dateTime = date.toISOString();
    estimate.replaceChildren(icon('clock', 'regular'), 'Ends at ' + localTime(date));
}

function updateFacts(movie) {
    const facts = $('#year_duration');
    facts.replaceChildren();
    const rating = Number(movie.vote_average || movie.rating);
    if (rating > 0) {
        const score = el('span', 'rating');
        score.title = movie.vote_average ? 'TMDb rating' : 'Library rating';
        score.setAttribute('aria-label', score.title + ' ' + rating.toFixed(1) + ' out of 10');
        score.append(icon('star'), rating.toFixed(1));
        facts.append(score);
    }
    for (const value of [movie.year, duration(movie)]) {
        if (value) facts.append(el('span', '', value));
    }
    for (const tag of [movie.contentRating, movie.videoFormat]) {
        if (tag && tag !== 'Unknown' && tag !== 'Not rated') facts.append(el('b', 'cert', tag));
    }
    if (!flags.widget && duration(movie)) {
        const estimate = el('time', 'ends-at');
        estimate.id = 'finishEstimate';
        estimate.title = 'Estimated finish if you start now';
        facts.append(estimate);
        updateFinishTime();
    }
    const genres = $('#genres');
    genres.replaceChildren(...(movie.genres || []).map(name => el('span', '', name)));
    genres.hidden = !genres.childElementCount;
}

function measureDescription() {
    const copy = $('#description');
    const toggle = $('#moreDescription');
    const clamp = flags.widget || flags.truncate || document.documentElement.hasAttribute('data-duo') ||
        !matchMedia('(max-width: 700px)').matches;
    if (toggle.getAttribute('aria-expanded') === 'true' && clamp && !flags.widget) return;
    copy.classList.toggle('limited', clamp);
    toggle.hidden = !clamp || flags.widget || copy.scrollHeight <= copy.clientHeight + 1;
    toggle.textContent = 'Read more';
    toggle.setAttribute('aria-expanded', 'false');
}

function updateDescription(movie) {
    const copy = $('#description');
    copy.textContent = movie.description || '';
    copy.parentElement.hidden = !movie.description;
    $('#moreDescription').setAttribute('aria-expanded', 'false');
    measureDescription();
}

function loadArtwork(movie) {
    $('#artwork').replaceChildren();
    const mobile = matchMedia('(max-width: 700px)').matches || navigator.connection?.saveData;
    const background = movie.background && movie.background + (mobile ? '?size=small' : '');
    loadBackground(background || movie.poster, !background);
    const poster = $('#poster_img');
    $('#cover .art-fallback span').textContent = movie.title;
    poster.hidden = true;
    poster.removeAttribute('src');
    poster.onload = () => { if (movie === current) poster.hidden = false; };
    poster.onerror = () => {
        if (movie !== current) return;
        poster.hidden = true;
        const alt = tmdbImage(movie.poster_path, 'w500');
        if (alt && poster.src !== alt) poster.src = alt;
    };
    if (movie.poster) poster.src = movie.poster;
}

async function enrich(movie, signal) {
    if (!movie.tmdb_id || !/^\d+$/.test(movie.tmdb_id)) return;
    const data = await api('/api/library/movie/' + movie.tmdb_id, {signal});
    if (signal.aborted || current !== movie) return;
    Object.assign(movie, {
        credits: data.credits, trailer: data.trailer, logo: data.logo, vote_average: data.vote_average,
        poster_path: data.poster_path, imdb_id: data.imdb_id,
        tracking_provider: data.tracking_provider, tracking_url: data.tracking_url,
    });
    if (data.logo && flags.logos) updateTitle(movie);
    if (!movie.contentRating) movie.contentRating = data.certification;
    if (!movie.year) movie.year = data.release_date?.slice(0, 4);
    if (!movie.genres?.length) movie.genres = data.genres?.map(genre => genre.name);
    if (!duration(movie) && data.runtime) {
        movie.duration_hours = Math.floor(data.runtime / 60);
        movie.duration_minutes = data.runtime % 60;
    }
    if (!movie.description && data.overview) {
        movie.description = data.overview;
        updateDescription(movie);
    }
    const poster = $('#poster_img');
    if (data.poster_path && (!movie.poster || poster.complete && !poster.naturalWidth)) {
        poster.src = tmdbImage(data.poster_path, 'w500');
    }
    if (data.backdrop_path && (!movie.background || backgroundRequest?.classList.contains('soft-cover'))) {
        loadBackground(tmdbImage(data.backdrop_path, 'w1280'));
    }
    updateFacts(movie);
    if (flags.widget) return;
    renderCredits(movie);
    renderLinks($('#externalLinks'), movie);
    if (data.belongs_to_collection?.id) {
        await updateCollection(movie, data.belongs_to_collection, signal);
    }
}

function resetCollection() {
    for (const control of [$('#collectionButton'), $('#collectionLink')]) {
        control.hidden = true;
        control.onclick = null;
    }
    $('#collectionLink').disabled = false;
}

async function updateCollection(movie, franchise, signal, open = false) {
    const link = $('#collectionLink');
    let collection;
    try {
        collection = await api('/api/library/collection/' + franchise.id, {signal});
        if (!Array.isArray(collection?.parts)) throw new Error('Missing collection details');
    } catch {
        if (signal.aborted || current !== movie) return;
        // A temporary lookup failure doesn't mean the viewer has seen every film.
        $('span', link).textContent = (franchise.name || 'Collection') + ' · Try again';
        link.disabled = false;
        link.hidden = false;
        link.onclick = () => {
            link.disabled = true;
            $('span', link).textContent = 'Checking collection…';
            updateCollection(movie, franchise, signal, true);
        };
        return;
    }
    if (signal.aborted || current !== movie) return;
    resetCollection();
    const progress = collectionProgress(collection.parts, movie.tmdb_id);
    const name = collection.name || franchise.name || 'Movie collection';
    const control = progress.count ? $('#collectionButton') : link;
    if (progress.count) {
        $('.badge', control).textContent = progress.count;
        $('strong', control).textContent = name;
        $('.warning-summary', control).textContent = progress.summary;
    } else {
        $('span', control).textContent = name;
    }
    control.onclick = () => showCollection({...collection, name}, progress);
    control.hidden = false;
    if (open) {
        control.focus({preventScroll: true});
        control.click();
    }
}

export function showWelcome(data) {
    metadataRequest?.abort();
    backgroundRequest = null;
    current = null;
    document.body.classList.remove('has-movie');
    $('#artwork').replaceChildren();
    $('#welcome').hidden = false;
    $('#movieContent').hidden = true;
    if ($('#previousPick')) $('#previousPick').hidden = true;
    if ($('#morePicks')) $('#morePicks').hidden = true;
    if (data?.total) {
        $('#welcomeCount').textContent = data.unwatched
            ? 'Pick from ' + data.unwatched.toLocaleString() + (data.unwatched === 1 ? ' unwatched movie' : ' unwatched movies') + ' on ' + services[data.service] + '.'
            : 'Revisit a favourite from your ' + services[data.service] + ' library.';
    }
    const shortcuts = $('#genreShortcuts');
    if (!shortcuts || !data?.facets) return;
    const top = data.facets.genre_shortcuts || [];
    shortcuts.replaceChildren(...top.map(name => button(name, 'choice', () => {
        filtersChanged({...defaultFilters(), genres: [name], watch_status: data.unwatched ? 'unwatched' : 'all'});
    })));
    shortcuts.parentElement.hidden = !top.length;
}

export function presentPick(data, filters, source) {
    metadataRequest?.abort();
    metadataRequest = new AbortController();
    const movie = data.movie;
    current = movie;
    remember(movie, source);
    document.body.classList.add('has-movie');
    $('#welcome').hidden = true;
    $('#movieContent').hidden = false;
    updateTitle(movie);
    updateFacts(movie);
    updateDescription(movie);
    loadArtwork(movie);
    if (!flags.widget) {
        const save = $('#saveButton');
        updateBookmark(save, movie);
        renderCredits(movie);
        renderLinks($('#externalLinks'), movie);
        resetCollection();
        $('#previousPick').hidden = !previousId();
        $('#morePicks').hidden = false;
        $('#matchCount').textContent = moviesLabel(data.count) + (filters.watch_status === 'unwatched' ? ' unwatched' : ' matched');
        $('#shelfTitle').textContent = data.suggestions.length && flags.next ? 'More picks' : 'Your selection';
        showFilters(filters, filtersChanged);
        const rail = $('#suggestions');
        rail.hidden = !flags.next || !data.suggestions.length;
        rail.replaceChildren(...(!flags.next ? [] : data.suggestions.map(item => libraryCard(item, () => selection(item.id)))));
        rail.scrollLeft = 0;
        updateArrows();
        document.title = movie.title + ' · Movie Roulette';
    }
    window.scrollTo({top: 0, behavior: 'instant'});
    $('#movieContent').scrollTop = 0;
    if ($('#morePicks')) $('#morePicks').scrollTop = 0;
    enrich(movie, metadataRequest.signal).catch(() => {
        // Keep local metadata and playback available when the external service is offline.
    });
}

function updateArrows() {
    const rail = $('#suggestions');
    if (!rail) return;
    const max = rail.scrollWidth - rail.clientWidth;
    document.querySelectorAll('[data-scroll]').forEach(control => {
        control.hidden = rail.hidden || max < 2;
        control.disabled = control.dataset.scroll === '1' ? rail.scrollLeft >= max - 1 : rail.scrollLeft < 1;
    });
}

// With a horizontal fold the lower pane scrolls from the controls through
// the credits into More picks. Reuse the same buttons, focus and handlers.
function placePickInfo() {
    const info = $('.pick-info');
    const stacked = document.documentElement.dataset.duo === 'tabletop';
    const host = stacked ? $('#morePicks') : $('.movie-details');
    if (info.parentNode === host) return;
    const before = stacked ? host.firstElementChild : null;
    if (host.moveBefore) host.moveBefore(info, before);
    else {
        const focus = info.contains(document.activeElement) && document.activeElement;
        host.insertBefore(info, before);
        if (focus) focus.focus({preventScroll: true});
    }
    $('#morePicks').scrollTop = 0;
}

export function setupFeature(select, change) {
    if (!flags.widget) {
        setInterval(updateFinishTime, 30000);
        document.addEventListener('visibilitychange', updateFinishTime);
    }
    selection = select;
    filtersChanged = change;
    $('#moreDescription').onclick = event => {
        const expanded = event.currentTarget.getAttribute('aria-expanded') !== 'true';
        event.currentTarget.setAttribute('aria-expanded', String(expanded));
        event.currentTarget.textContent = expanded ? 'Read less' : 'Read more';
        $('#description').classList.toggle('limited', !expanded);
    };
    function measureFeature() {
        if (updatingDescription) return;
        updatingDescription = true;
        requestAnimationFrame(() => {
            if (current) measureDescription();
            updateArrows();
            updatingDescription = false;
        });
    }
    window.addEventListener('resize', measureFeature);
    window.addEventListener('screen-layout', measureFeature);
    if (flags.widget) return;
    placePickInfo();
    window.addEventListener('screen-layout', placePickInfo);
    $('#saveButton').onclick = event => toggleSaved(event.currentTarget);
    $('#previousPick').onclick = () => previousId() && select(previousId(), 'previous');
    $('#btn_watch')?.addEventListener('click', () => showClients(current));
    $('#trailer_link')?.addEventListener('click', () => trailer(current));
    $('#suggestions').addEventListener('scroll', updateArrows, {passive: true});
    document.querySelectorAll('[data-scroll]').forEach(control => {
        control.onclick = () => {
            const rail = $('#suggestions');
            rail.scrollBy({left: Number(control.dataset.scroll) * rail.clientWidth * .85, behavior: calm.matches ? 'instant' : 'smooth'});
        };
    });
    document.addEventListener('saved-change', event => {
        if (current?.id === event.detail.id) current.saved = event.detail.saved;
    });
}
