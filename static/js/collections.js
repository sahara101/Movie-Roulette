document.addEventListener('DOMContentLoaded', async function () {
    const byId = id => document.getElementById(id);
    const grid = byId('collection-grid');
    const search = byId('search-collections');
    const clearSearch = byId('clear-search-btn');
    const random = byId('random-collection-btn');
    const sort = byId('sort-collections');
    const filters = document.querySelectorAll('.franchise-filters [data-filter]');
    const message = byId('collections-message');
    const more = byId('more-collections');
    const loading = byId('loading-overlay');
    const cacheContent = byId('loading-content').cloneNode(true);
    const modal = byId('collection_modal');
    const info = byId('collection_info_container');
    const clients = byId('client_prompt');
    const details = byId('movie_data_overlay');
    const cinema = document.body.classList.contains('cinema-mode');
    let ui, films, playback;
    const serviceNames = { plex: 'Plex', jellyfin: 'Jellyfin', emby: 'Emby' };
    const pending = new Set();
    const batchSize = 24;
    let all = [];
    let matches = [];
    let filter = cinema && location.hash === '#requested' ? 'requested' : 'all';
    filters.forEach(control => control.setAttribute('aria-pressed', String(control.dataset.filter === filter)));
    let service;
    let libraryScope;
    let providerLabel = 'Tracker';
    let active = null;
    let opener;
    let requestService;
    let requestServiceLoad;
    let batchBusy = false;
    let refreshGrid = false;
    let clientOpener;
    let clientLoad = 0;
    let loadId = 0;
    let pollTimer;
    let lastProgress = 0;
    let progressState;
    let waiting = false;

    function element(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text != null) node.textContent = text;
        return node;
    }

    function button(className, text, action) {
        const node = element('button', className, text);
        node.type = 'button';
        node.addEventListener('click', action);
        return node;
    }

    function getCsrfToken() {
        return document.querySelector('meta[name="csrf-token"]')?.content || '';
    }

    async function readJson(url, options = {}, allowConflict = false, limit = 30000) {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), limit);
        try {
            const response = await fetch(url, { ...options, signal: controller.signal });
            const data = await response.json().catch(() => null);
            if (!data || response.redirected || (!response.ok && !(allowConflict && response.status === 409))) {
                if (response.redirected || [401, 403].includes(response.status)) {
                    throw new Error('Your session expired. Reload the page to sign in.');
                }
                const error = new Error(data?.error || 'The server did not return a valid response.');
                error.retryBuild = data?.retry_build === true;
                throw error;
            }
            return { data, status: response.status };
        } finally {
            clearTimeout(timeout);
        }
    }

    function showMessage(text, label, action) {
        message.replaceChildren(element('span', '', text));
        if (label) message.append(button('filter-shuffle', label, action));
        message.classList.remove('hidden');
    }

    function showProgress(data) {
        const percent = Math.max(0, Math.min(100, Math.round(Number(data.progress) || 0)));
        const phase = data.phase || (percent ? 'loading' : 'preparing');
        const completed = Number(data.completed) || 0;
        const total = Number(data.total) || 0;
        // A poll can arrive after a newer socket update. Count real movement
        // within a single percentage point, even on very large libraries.
        if (progressState && (percent < progressState.percent ||
            (percent === progressState.percent && phase === progressState.phase &&
             completed <= progressState.completed))) return;
        progressState = {percent, phase, completed};
        lastProgress = Date.now();
        if (!byId('loading-bar-container') || !loading.contains(cacheContent)) {
            loading.replaceChildren(cacheContent);
        }
        loading.classList.remove('hidden');
        const bar = byId('loading-bar-container');
        const labels = {
            preparing: 'Opening your library…', tracking: 'Checking watch history…',
            movies: 'Checking movies', collections: 'Updating collections',
            saving: 'Saving collections…', complete: 'Collections ready',
        };
        const count = total ? ` · ${completed.toLocaleString()} of ${total.toLocaleString()}` : '';
        cacheContent.querySelector('.loading-status').textContent = (labels[phase] || 'Loading collections') + count;
        cacheContent.querySelector('.loading-count').textContent = percent ? `${percent}%` : '';
        if (cinema) byId('collection-count').dataset.screenDetail = percent ? `${percent}% ready` : 'Preparing…';
        if (percent) bar.setAttribute('aria-valuenow', percent);
        else bar.removeAttribute('aria-valuenow');
        byId('loading-progress').style.width = percent ? `${percent}%` : '';
    }

    function loadFailed(error) {
        loadId++;
        clearTimeout(pollTimer);
        waiting = false;
        progressState = null;
        lastProgress = 0;
        loading.classList.add('hidden');
        grid.setAttribute('aria-busy', 'false');
        if (cinema) byId('collection-count').dataset.screenDetail = 'Unavailable';
        showMessage(error.message || 'Could not load collections.', 'Try again',
            () => loadCollections(false, error.retryBuild === true));
    }

    async function loadCollections(poll = false, force = false) {
        const id = ++loadId;
        clearTimeout(pollTimer);
        grid.setAttribute('aria-busy', 'true');
        message.classList.add('hidden');
        try {
            if (!poll) {
                if (!all.length) showMessage('Loading collections…');
                const { data } = await readJson('/current_service');
                if (id !== loadId) return;
                service = data.service;
                if (!serviceNames[service]) throw new Error('No media server is available.');
                if (!cinema && typeof currentService !== 'undefined') currentService = service;
            }

            let rebuild = force;
            try {
                rebuild ||= !poll && Boolean(sessionStorage.getItem('collections_force_refresh'));
            } catch { /* Session storage may be disabled. */ }

            const { data, status } = rebuild
                ? await readJson('/api/collections/build_cache', {
                    method: 'POST', headers: { 'X-CSRFToken': getCsrfToken() }
                }, true)
                : await readJson(`/api/collections?service_name=${encodeURIComponent(service)}${poll ? '&wait=1' : ''}`);
            if (id !== loadId) return;
            if (rebuild) {
                try { sessionStorage.removeItem('collections_force_refresh'); } catch { /* Storage is optional. */ }
            }

            if (rebuild || status === 202) {
                waiting = true;
                showProgress(data);
                if (Date.now() - lastProgress > 300000) {
                    throw new Error('Collections are still being prepared. Check again in a moment.');
                }
                // Builds may finish before Socket.IO connects, or in a different tab.
                pollTimer = setTimeout(() => loadCollections(true), data.status === 'retry' ? 500 : 2500);
                return;
            }
            if (!Array.isArray(data.collections)) throw new Error('Could not read the collection list.');
            if (!data.scope || data.service !== service || (ui?.library.scope && ui.library.scope !== data.scope)) {
                throw new Error('Your active library changed. Reload collections to continue.');
            }
            libraryScope = data.scope;
            if (cinema) Object.assign(ui.library, {scope: libraryScope, service});
            providerLabel = data.tracking_provider_label || 'Tracker';
            all = data.collections.map(collection => {
                const movies = [...(collection.movies || [])].sort((a, b) =>
                    (a.release_date || '9999').localeCompare(b.release_date || '9999')
                );
                return {
                    ...collection, movies,
                    terms: normalize([collection.name, ...movies.map(movie => movie.title)].join(' ')),
                    stats: summarize(movies),
                };
            });
            waiting = false;
            progressState = null;
            grid.setAttribute('aria-busy', 'false');
            loading.classList.add('hidden');
            search.placeholder = cinema
                ? 'Collection or movie'
                : `Search ${all.length} collections…`;
            applyFilters();
        } catch (error) {
            if (id === loadId) loadFailed(error);
        }
    }

    function subscribeToProgress() {
        // Reuse the Modern theme’s socket. Cinema has its own single connection.
        const updates = cinema ? window.io?.({transports: ['websocket'], reconnectionAttempts: 5})
            : typeof socket !== 'undefined' && socket;
        if (!updates) return;
        // Only a pending response from this library can open the progress UI.
        // A scheduled update or a second tab must never interrupt browsing.
        const relevant = data => waiting && (!data?.service || data.service === service);
        updates.on('collections_cache_progress', data => {
            if (data && relevant(data)) showProgress(data);
        });
        updates.on('collections_cache_complete', data => {
            if (relevant(data)) loadCollections(true);
        });
        updates.on('collections_cache_error', data => {
            if (relevant(data)) loadCollections(true);
        });
    }

    const normalize = value => String(value).normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
    const watched = movie => movie.is_watched || ['Watched', 'Request Watched'].includes(movie.status);
    const requested = movie => movie.is_requested || movie.status === 'Requested';
    const missing = movie => !movie.in_library && !requested(movie) && !movie.is_available;

    function summarize(movies) {
        let seen = 0, ready = 0, absent = 0, queued = 0;
        for (const movie of movies) {
            if (watched(movie)) seen++;
            if (movie.in_library && !watched(movie)) ready++;
            if (missing(movie)) absent++;
            if (!movie.in_library && requested(movie)) queued++;
        }
        return {
            seen, ready, missing: absent, requested: queued,
            started: seen > 0 && seen < movies.length,
            fraction: movies.length ? seen / movies.length : 0,
        };
    }

    function applyFilters(keepLimit = false) {
        const term = normalize(search.value.trim());
        clearSearch.hidden = !search.value;
        matches = all.filter(item => (filter === 'all' || item.stats[filter]) && item.terms.includes(term));
        if (sort?.value === 'title') matches.sort((a, b) => a.name.localeCompare(b.name));
        if (sort?.value === 'progress') matches.sort((a, b) => b.stats.fraction - a.stats.fraction);
        if (sort?.value === 'size') matches.sort((a, b) => b.movies.length - a.movies.length);
        const limit = keepLimit ? Math.max(grid.childElementCount, batchSize) : batchSize;
        grid.replaceChildren();
        if (cinema && !keepLimit) grid.parentElement.scrollTop = 0;
        random.disabled = !matches.length;
        if (cinema) {
            const count = matches.length === all.length ? all.length : `${matches.length} of ${all.length}`;
            const films = matches.reduce((n, item) => n + item.movies.length, 0);
            const summary = byId('collection-count');
            const movieCount = `${films} ${films === 1 ? 'movie' : 'movies'}`;
            summary.dataset.screenLabel = `${count} ${all.length === 1 ? 'collection' : 'collections'}`;
            summary.dataset.screenDetail = movieCount;
            summary.textContent = `${count} ${all.length === 1 ? 'franchise' : 'franchises'} · ${movieCount}`;
        }
        message.classList.add('hidden');
        if (!all.length) {
            showMessage('No unfinished collections found in this library.');
        } else if (!matches.length) {
            showMessage('No collections match these filters.', 'Clear filters', () => {
                search.value = '';
                selectFilter('all');
                search.focus();
            });
        }
        appendCards(limit);
    }

    function selectFilter(value) {
        filter = value;
        filters.forEach(control => control.setAttribute('aria-pressed', control.dataset.filter === filter));
        applyFilters();
    }

    function appendCards(count = batchSize) {
        const fragment = document.createDocumentFragment();
        const start = grid.childElementCount;
        matches.slice(start, start + count).forEach(item => fragment.append(collectionCard(item)));
        grid.append(fragment);
        more.classList.toggle('hidden', grid.childElementCount >= matches.length);
    }

    function poster(path) {
        const image = element('img');
        const fallback = () => {
            image.classList.add('no-poster');
            image.src = cinema ? '/static/icons/icon-mark.svg' : '/static/images/no_poster.jpg';
        };
        image.alt = '';
        image.loading = 'lazy';
        image.decoding = 'async';
        if (path) {
            image.addEventListener('error', fallback, { once: true });
            image.src = `https://image.tmdb.org/t/p/w500${path}`;
        } else {
            fallback();
        }
        return image;
    }

    function review(item, isMovie) {
        const node = element('div', 'card_right__review');
        const overview = item.overview || '';
        const paragraph = element('p', '', overview || 'No overview available.');
        node.append(paragraph);
        if (overview || (cinema && isMovie)) {
            const link = element('a', 'read-more-link', overview ? 'Read more' : 'View on TMDb');
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.href = `https://www.themoviedb.org/${isMovie ? 'movie' : 'collection'}/${encodeURIComponent(item.id)}`;
            link.setAttribute('aria-label', `Read more about ${item.title || item.name} on TMDb`);
            if (cinema) link.append(element('i', 'fa-solid fa-arrow-up-right-from-square'));
            node.append(link);
        }
        return node;
    }

    function collectionCard(item) {
        const card = element('article', 'collection-card');
        card.dataset.collectionId = item.id;
        const left = element('div', 'card_left');
        left.append(poster(item.poster_path));
        const right = element('div', 'card_right');
        const title = element(cinema ? 'h2' : 'h1');
        if (cinema) {
            const open = button('franchise-open', item.name, event => openCollectionModal(item, event.currentTarget));
            open.setAttribute('aria-haspopup', 'dialog');
            title.append(open);
        } else {
            title.textContent = item.name;
            card.tabIndex = 0;
            card.setAttribute('role', 'button');
            card.setAttribute('aria-label', item.name);
            card.addEventListener('click', event => {
                if (!event.target.closest('a')) openCollectionModal(item);
            });
            keyboardClick(card);
        }
        right.append(title);
        const description = element('div', 'card_right__details');
        description.append(review(item, false));
        right.append(description);
        if (cinema) {
            const progress = element('div', 'franchise-progress');
            const line = element('div', 'franchise-progress-label');
            const { seen, ready, requested, missing, fraction } = item.stats;
            line.append(element('span', '', `${seen} / ${item.movies.length} watched`));
            const status = ready ? `${ready} ready` : missing ? `${missing} missing` : requested ? `${requested} requested` : '';
            line.append(element('span', ready ? 'ready' : '', status));
            const meter = element('div', 'franchise-meter');
            const fill = element('div');
            fill.style.width = `${100 * fraction}%`;
            meter.append(fill);
            progress.append(line, meter);
            right.append(progress);
        }
        card.append(left, right);
        return card;
    }

    function movieCard(movie) {
        const card = element('article', 'collection-card modal-movie-card');
        const left = cinema ? button('card_left', '', event => openDetails(movie, event.currentTarget))
            : element('div', 'card_left');
        if (!cinema) {
            left.tabIndex = 0;
            left.setAttribute('role', 'button');
            left.addEventListener('click', () => openDetails(movie));
            keyboardClick(left);
        }
        left.dataset.tmdbId = movie.id;
        left.setAttribute('aria-label', `Details for ${movie.title}`);
        left.append(poster(movie.poster_path));
        const right = element('div', 'card_right');
        const year = movie.release_date ? ` (${movie.release_date.slice(0, 4)})` : '';
        const title = element(cinema ? 'h4' : 'h1');
        const titleLink = cinema ? button('movie-title-link', movie.title + year, event => openDetails(movie, event.currentTarget))
            : element('a', 'movie-title-link', movie.title + year);
        if (cinema) {
            titleLink.setAttribute('aria-haspopup', 'dialog');
            left.setAttribute('aria-haspopup', 'dialog');
        } else {
            titleLink.href = 'https://www.themoviedb.org/movie/' + encodeURIComponent(movie.id);
            titleLink.target = '_blank';
            titleLink.rel = 'noopener noreferrer';
        }
        title.append(titleLink);
        const description = element('div', 'card_right__details');
        const actions = element('div', 'collection-movie-actions');
        if (movie.in_library) {
            const watch = button('action-button watch-button', watched(movie) ? 'Rewatch' : 'Watch',
                () => cinema ? playback.showFilmClients(movie) : showClientsForPoster(movie.id));
            watch.setAttribute('aria-label', `${watch.textContent} ${movie.title}`);
            if (!cinema || ui.flags.watch) actions.append(watch);
        } else {
            if (watched(movie)) actions.append(element('span', 'movie-status status-watched', `On ${providerLabel}`));
            if (movie.is_available) {
                actions.append(element('span', 'movie-status status-available', 'Available'));
            } else if (requested(movie)) {
                actions.append(element('span', 'movie-status status-requested', 'Requested'));
            } else {
                const request = button('action-button request-button', 'Request', () => requestMovie(movie.id));
                request.setAttribute('aria-label', `Request ${movie.title}`);
                request.dataset.movieId = movie.id;
                actions.append(request);
            }
        }
        description.append(review(movie, true), actions);
        right.append(title, description);
        card.append(left, right);
        return card;
    }

    async function openDetails(movie, control) {
        if (cinema) {
            // Safari does not focus a clicked button by default. Give the
            // native dialog a return target inside the scrolled collection.
            control.focus({preventScroll: true});
            const provider = missing(movie) ? requestServiceLoad?.then(serviceLabel) : null;
            films.movieDetails({...movie, is_watched: watched(movie), is_requested: requested(movie)}, provider,
                {seriesCard: control.closest('.modal-movie-card')});
            return;
        }
        const source = active;
        try {
            showContextLoadingOverlay('movie');
            await openMovieDataOverlay(Number(movie.id));
            if (active !== source) {
                closeMovieDataOverlay();
                return;
            }
            byId('movie_data_overlay_close')?.focus();
        } catch {
            loading.classList.add('hidden');
            showToast('Could not open movie details. Please try again.', 'error');
        }
    }

    function openCollectionModal(item, trigger = document.activeElement) {
        opener = trigger;
        active = item;
        requestService = null;
        requestServiceLoad = null;
        modal.classList.toggle('two-movie-collection', item.movies.length === 2);
        const header = element('div', 'collection-info-header');
        const name = element('h3', '', cinema ? item.name : `Part of ${item.name}`);
        name.id = 'franchise-name';
        header.append(name);
        if (cinema) {
            const summary = element('p');
            summary.id = 'franchise-summary';
            header.append(summary);
        }
        const list = element('div', 'collection-movies');
        item.movies.forEach(movie => list.append(movieCard(movie)));
        if (!item.movies.length) list.append(element('p', '', 'No movies listed yet.'));
        const footer = element('div', 'action-buttons');
        const requestAll = button('action-button request-button', '', () => {
            if (active) requestPreviousMovies(active.movies.filter(missing));
        });
        requestAll.id = 'request_collection_movies';
        const dismiss = button('action-button dismiss-button', 'Dismiss', dismissCollection);
        dismiss.id = 'dismiss_collection';
        footer.append(requestAll, dismiss);
        const note = element('div', 'franchise-note');
        note.id = 'franchise-request-note';
        note.setAttribute('role', 'status');
        if (cinema) {
            const index = element('div', 'series-index');
            const guide = element('div', 'series-bottom');
            index.append(header, list);
            guide.append(films.seriesOverview(item, item.movies, watched), note, footer);
            info.replaceChildren(index, guide);
        } else {
            info.replaceChildren(header, list, note, footer);
        }
        modal.classList.remove('hidden');
        if (cinema) {
            // A tap in Safari can leave the search field focused. Let the
            // native dialog return to this card without scrolling back up.
            trigger?.focus({ preventScroll: true });
            modal.showModal();
        }
        modal.querySelector('.collection-modal-content').scrollTop = 0;
        info.scrollTop = 0;
        byId('collection_modal_close').focus({ preventScroll: true });
        if (!modal.contains(document.activeElement)) {
            (list.querySelector('[data-tmdb-id]') || dismiss).focus({ preventScroll: true });
        }
        updateActions();
        if (item.movies.some(missing)) loadRequestService();
    }

    function dismissCollection() {
        if (cinema) ui.dismiss(modal);
        else closeCollection();
    }

    function closeCollection() {
        const id = opener?.closest('.collection-card')?.dataset.collectionId;
        active = null;
        if (cinema && modal.open) modal.close();
        if (cinema) ui.placeNotice();
        modal.classList.add('hidden');
        if (refreshGrid) {
            applyFilters(true);
            refreshGrid = false;
        }
        const previous = id && [...grid.children].find(card => card.dataset.collectionId === id);
        const target = opener?.isConnected ? opener : previous?.querySelector('.franchise-open');
        (target || grid.querySelector('.franchise-open, [role="button"]') || search).focus({ preventScroll: true });
    }

    async function checkRequestServiceAvailability() {
        try {
            const { data } = await readJson('/api/requests/status');
            return { available: Boolean(data.available), service: data.service };
        } catch {
            return { available: false, service: null, failed: true };
        }
    }

    function serviceLabel(result) {
        return result?.available ? {seerr: 'Seerr', ombi: 'Ombi'}[result.service] : null;
    }

    async function loadRequestService() {
        const note = byId('franchise-request-note');
        note.textContent = 'Checking request service…';
        requestServiceLoad = checkRequestServiceAvailability();
        const result = await requestServiceLoad;
        if (!note.isConnected || !active) return;
        requestService = result;
        note.replaceChildren();
        if (result.failed) {
            note.append('Could not check the request service. ', button('filter-shuffle', 'Try again', loadRequestService));
        } else if (!result.available && (!cinema || ui.flags.canConfigure)) {
            const link = element('a', 'request-setup', 'Set up Seerr or Ombi');
            link.href = '/settings#requests';
            note.append(link, ' to request missing movies.');
        }
        updateActions();
    }

    function updateActions() {
        if (!active) return;
        const { seen, ready, missing: absent, requested: queued } = active.stats;
        if (cinema) {
            const counts = [];
            if (ready) counts.push(`${ready} ready to watch`);
            if (absent) counts.push(`${absent} missing`);
            if (queued) counts.push(`${queued} requested`);
            const progress = element('span', 'series-seen', `${seen} of ${active.movies.length} watched`);
            if (counts.length) progress.append(' · ');
            byId('franchise-summary').replaceChildren(progress, counts.join(' · '));
        }
        const name = serviceLabel(requestService) || 'your request service';
        const available = Boolean(serviceLabel(requestService));
        const disabled = !available || batchBusy;
        const bulk = byId('request_collection_movies');
        // .action-button has display:flex!important in the original skins.
        if (!absent) {
            bulk?.remove();
        } else if (bulk) {
            bulk.textContent = `Request Missing Movies (${absent})`;
            bulk.title = available ? `Request all ${absent} using ${name}` : 'Request service unavailable';
            bulk.disabled = disabled || pending.size > 0 || active.movies.some(movie => missing(movie) && films?.requestState(movie.id));
        }
        info.querySelectorAll('.request-button[data-movie-id]').forEach(control => {
            const current = films?.requestState(control.dataset.movieId);
            const busy = pending.has(control.dataset.movieId) || current === 'checking' || current === 'sending';
            control.textContent = current === 'checking' ? 'Checking…' : current === 'unverified' ? 'Check again'
                : busy ? 'Requesting…' : 'Request';
            const film = active.movies.find(movie => String(movie.id) === control.dataset.movieId);
            if (film) control.setAttribute('aria-label', control.textContent + ' ' + film.title);
            control.title = available ? `Request using ${name}` : 'Request service unavailable';
            control.disabled = disabled || busy;
        });
    }

    function markRequested(id, state = 'requested') {
        const available = state === 'available';
        let changed = false;
        for (const item of all) {
            const movie = item.movies.find(movie => String(movie.id) === id);
            if (!movie || !missing(movie)) continue;
            changed = true;
            movie.is_watched = watched(movie);
            movie.is_requested = !available;
            movie.is_available = available;
            movie.status = available ? 'Available' : 'Requested';
            item.stats = summarize(item.movies);
        }
        if (!changed) return;
        info.querySelectorAll('.request-button[data-movie-id]').forEach(control => {
            if (control.dataset.movieId !== id) return;
            const focused = document.activeElement === control;
            const poster = control.closest('.modal-movie-card').querySelector('.card_left');
            const status = element('span', 'movie-status status-' + state, available ? 'Available' : 'Requested');
            control.replaceWith(status);
            if (focused) poster.focus({preventScroll: true});
        });
        if (active) refreshGrid = true;
        else applyFilters(true);
    }

    async function requestMovie(movieId, showNotification = true, movie, providerInfo = requestService) {
        const id = String(movieId);
        if (pending.has(id)) return false;
        const source = movie || active?.movies.find(item => String(item.id) === id);
        if (cinema) {
            const provider = serviceLabel(providerInfo);
            if (!provider || !source || !missing(source)) return false;
            if (films.requestState(id) === 'unverified') {
                await films.checkRequest(id);
                return false;
            }
            try {
                await films.requestMovie(source, provider);
                if (showNotification) ui.notify('Requested through ' + provider);
                return true;
            } catch (error) {
                if (showNotification) ui.notify(error.message, true);
                return false;
            }
        }
        const detailButton = byId('request_movie_button');
        const fromDetails = detailButton?.dataset.movieId === id;
        if (fromDetails) {
            detailButton.disabled = true;
            detailButton.textContent = 'Requesting…';
        }
        pending.add(id);
        updateActions();
        try {
            await readJson('/api/request_movie', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                body: JSON.stringify({ movie_id: movieId, title: source?.title, poster_path: source?.poster_path,
                    scope: libraryScope, service: providerInfo?.service || undefined }),
                credentials: 'include',
            });
            markRequested(id);
            if (fromDetails) detailButton.textContent = 'Requested';
            if (showNotification) showToast('Movie requested successfully!');
            return true;
        } catch (error) {
            if (fromDetails) {
                detailButton.disabled = false;
                detailButton.textContent = 'Request';
            }
            if (showNotification) showToast(error.message || 'Could not request movie.', 'error');
            return false;
        } finally {
            pending.delete(id);
            updateActions();
        }
    }

    function confirmRequests(count) {
        if (cinema) {
            return new Promise(resolve => {
                const {dialog, content} = ui.panel('Request Multiple Movies');
                dialog.setAttribute('role', 'alertdialog');
                const controls = element('div', 'actions');
                const cancel = button('action', 'Cancel', () => dialog.close());
                controls.append(cancel, button('action primary', 'Request Movies', () => dialog.close('send')));
                content.append(element('p', 'copy', `Request all ${count} missing movies from this collection?`), controls);
                dialog.addEventListener('close', () => resolve(dialog.returnValue === 'send'), {once: true});
                cancel.focus();
            });
        }
        return new Promise(resolve => {
            const dialog = element('div', 'trakt-confirm-dialog');
            dialog.setAttribute('role', 'alertdialog');
            dialog.setAttribute('aria-modal', 'true');
            dialog.setAttribute('aria-labelledby', 'request-confirm-title');
            dialog.setAttribute('aria-describedby', 'request-confirm-text');
            const content = element('div', 'dialog-content');
            const title = element('h3', '', 'Request Multiple Movies');
            title.id = 'request-confirm-title';
            const question = element('p', '', `Request all ${count} missing movies from this collection?`);
            question.id = 'request-confirm-text';
            const finish = answer => {
                dialog.remove();
                byId('request_collection_movies')?.focus();
                resolve(answer);
            };
            const controls = element('div', 'dialog-buttons');
            const cancel = button('cancel-button', 'Cancel', () => finish(false));
            controls.append(cancel, button('submit-button', 'Request Movies', () => finish(true)));
            content.append(title, question, controls);
            dialog.append(content);
            dialog.addEventListener('click', event => { if (event.target === dialog) finish(false); });
            document.body.append(dialog);
            cancel.focus();
        });
    }

    async function requestPreviousMovies(movies) {
        if (!movies?.length || batchBusy || pending.size) return false;
        // The user can close this collection or open another while a confirmed
        // batch runs. Keep its original movies and provider for every request.
        const provider = requestService;
        if (movies.length > 1 && !await confirmRequests(movies.length)) return false;
        batchBusy = true;
        updateActions();
        let succeeded = 0;
        try {
            for (const movie of movies) {
                if (await requestMovie(movie.id, false, movie, provider)) {
                    movie.is_requested = true;
                    movie.status = 'Requested';
                    succeeded++;
                }
            }
        } finally {
            batchBusy = false;
            updateActions();
        }
        if (succeeded) document.querySelector('.collection-warning')?.remove();
        if (succeeded < movies.length) {
            showToast(`Requested ${succeeded} of ${movies.length} movies. Try the remaining requests again.`, 'error');
            return false;
        }
        showToast(`Successfully requested ${succeeded} ${succeeded === 1 ? 'movie' : 'movies'}!`);
        return true;
    }

    async function showClientsForPoster(movieId) {
        const id = ++clientLoad;
        clientOpener = document.activeElement;
        const list = byId('list_of_clients');
        list.replaceChildren(element('div', 'no-clients-message', 'Finding devices…'));
        clients.classList.remove('hidden');
        byId('client_prompt_close').focus();
        const [devices, web] = await Promise.all([
            readJson(`/clients?scope=${encodeURIComponent(libraryScope)}`).then(result => result.data).catch(() => null),
            readJson(`/api/web_client_info?scope=${encodeURIComponent(libraryScope)}`).then(result => result.data).catch(() => null),
        ]);
        if (id !== clientLoad) return;
        list.replaceChildren();
        if (Array.isArray(devices)) {
            devices.forEach(device => {
                list.append(button('client', device.title, async () => {
                    const shown = await showDeviceProgress('list_of_clients', `Starting on ${device.title}…`,
                        () => playMovieFromPoster(device.id, movieId), device.id === 'apple_tv');
                    if (shown && !clients.classList.contains('hidden')) closeClientPrompt();
                }));
            });
        }
        if (web && !web.error && web.service === service) {
            const open = button('client web-client', `Open in ${serviceNames[web.service]}`, async () => {
                open.disabled = true;
                let serviceId;
                try {
                    serviceId = (await resolveMovie(movieId)).web_id;
                } catch (error) {
                    open.disabled = false;
                    showToast(error.message, 'error');
                    return;
                }
                if (id !== clientLoad) return;
                const url = serviceId && buildWebClientUrl(web, serviceId);
                if (url && /^https?:\/\//i.test(url)) {
                    closeClientPrompt();
                    window.open(url, '_blank', 'noopener,noreferrer');
                } else {
                    open.disabled = false;
                    showToast('Could not open this movie in the web player.', 'error');
                }
            });
            list.append(open);
        }
        if (!list.childElementCount) {
            list.append(element('div', 'no-clients-message', devices ?
                'No available clients found.' : 'Could not load playback devices.'));
            list.append(button('client', 'Try again', () => {
                closeClientPrompt();
                showClientsForPoster(movieId);
            }));
        }
    }

    async function resolveMovie(tmdbId) {
        const { data } = await readJson(`/api/library/resolve/${encodeURIComponent(tmdbId)}?scope=${encodeURIComponent(libraryScope)}`);
        return data;
    }

    async function playMovieFromPoster(clientId, tmdbId) {
        try {
            const movie = await resolveMovie(tmdbId);
            const playback = await readJson(`/play_movie/${encodeURIComponent(clientId)}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                body: JSON.stringify({ scope: libraryScope, movie_id: movie.movie_id }),
            }, false, 75000);
            if (playback.data.status !== 'playing') {
                throw new Error(playback.data.error || 'Failed to start playback.');
            }
        } catch (error) {
            showToast(error.message || 'Could not play this movie.', 'error');
        }
    }

    function closeClientPrompt() {
        clientLoad++;
        clients.classList.add('hidden');
        clientOpener?.focus({ preventScroll: true });
    }

    function showToast(text, type = 'success') {
        if (cinema) return ui.notify(text, type === 'error');
        let container = document.querySelector('.toast-container');
        if (!container) {
            container = element('div', 'toast-container');
            document.body.append(container);
        }
        const toast = element('div', `toast ${type}`);
        toast.setAttribute('role', type === 'error' ? 'alert' : 'status');
        const icon = element('i', `toast-icon fa-solid ${type === 'error' ? 'fa-circle-exclamation' : 'fa-check'}`);
        icon.setAttribute('aria-hidden', 'true');
        toast.append(icon, element('div', 'toast-message', text));
        container.append(toast);
        setTimeout(() => {
            toast.classList.add('removing');
            setTimeout(() => {
                toast.remove();
                if (!container.children.length) container.remove();
            }, 300);
        }, type === 'error' ? 6000 : 3000);
    }

    function keyboardClick(node) {
        node.addEventListener('keydown', event => {
            if (event.target === node && ['Enter', ' '].includes(event.key)) {
                event.preventDefault();
                node.click();
            }
        });
    }

    document.addEventListener('keydown', event => {
        if (cinema) return; // Native dialogs manage focus and Escape in stack order.
        const confirm = document.querySelector('.trakt-confirm-dialog');
        const top = confirm || [clients, details, modal].find(node => !node.classList.contains('hidden'));
        if (!top) return;
        if (event.key === 'Escape') {
            event.preventDefault();
            if (confirm) confirm.querySelector('.cancel-button')?.click();
            else if (top === clients) closeClientPrompt();
            else if (top === details) byId('movie_data_overlay_close')?.click();
            else closeCollection();
        }
        if (event.key === 'Tab') {
            const controls = Array.from(top.querySelectorAll('button:enabled, a[href], [tabindex="0"], iframe'))
                .filter(control => control.getClientRects().length);
            if (!controls.length) return;
            const first = controls[0], last = controls[controls.length - 1];
            if (!top.contains(document.activeElement) ||
                document.activeElement === (event.shiftKey ? first : last)) {
                event.preventDefault();
                (event.shiftKey ? last : first).focus();
            }
        }
    });

    if (cinema) {
        try {
            [ui, films, playback] = await Promise.all([
                import('./cinema/library.js'), import('./cinema/details.js'), import('./cinema/playback.js'),
            ]);
        } catch {
            grid.setAttribute('aria-busy', 'false');
            showMessage('Couldn’t load the collection controls.', 'Reload', () => location.reload());
            return;
        }
        modal.addEventListener('close', () => { if (active && !modal.open) closeCollection(); });
        document.addEventListener('request-state', ({detail: {id, state}}) => {
            if (state === 'requested' || state === 'available') markRequested(id, state);
            updateActions();
        });
    } else {
        modal.addEventListener('click', event => { if (event.target === modal) closeCollection(); });
        byId('client_prompt_close').addEventListener('click', closeClientPrompt);
        clients.addEventListener('click', event => { if (event.target === clients) closeClientPrompt(); });
        // Shared v5 movie detail controls use these entry points.
        Object.assign(window, {
            getCsrfToken, checkRequestServiceAvailability, requestMovie, requestPreviousMovies,
            showClientsForPoster, playMovieFromPoster, closeClientPrompt, showToast,
        });
    }
    byId('collection_modal_close').addEventListener('click', dismissCollection);
    search.addEventListener('input', () => applyFilters());
    clearSearch.addEventListener('click', () => {
        search.value = '';
        applyFilters();
        search.focus();
    });
    filters.forEach(control => control.addEventListener('click', () => selectFilter(control.dataset.filter)));
    sort?.addEventListener('change', () => applyFilters());
    random.addEventListener('click', () => {
        if (matches.length) openCollectionModal(matches[Math.floor(Math.random() * matches.length)], random);
    });
    more.addEventListener('click', () => {
        const start = grid.childElementCount;
        appendCards();
        grid.children[start]?.querySelector('.franchise-open')?.focus();
    });
    if ('IntersectionObserver' in window) {
        const observer = new IntersectionObserver(entries => {
            if (entries.some(entry => entry.isIntersecting)) appendCards();
        }, { rootMargin: '400px' });
        observer.observe(more);
    }

    subscribeToProgress();
    loadCollections();
});
