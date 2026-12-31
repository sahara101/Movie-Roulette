import {
    $, button, debounce, discover, el, empty, goToPick, library, libraryCard, moviesLabel, notify,
} from './library.js';

const pageSize = 24;

function criteria({shelf, genre, query}) {
    return {
        watch_status: ['watched', 'unwatched'].includes(shelf) ? shelf : 'all',
        saved: shelf === 'saved' ? '1' : '',
        max_runtime: shelf === 'short' ? 90 : '',
        genres: genre, query,
    };
}

// Keep only the controls and a movie ID in this history entry. Returning via
// Back should fetch fresh cards without replaying every page of a long list.
function returningTo() {
    const view = history.state?.collection;
    if (!library.scope || view?.scope !== library.scope) return {};
    if (![...document.querySelectorAll('[data-shelf]')].some(tab => tab.dataset.shelf === view.shelf)) return {};
    if (!$('#collectionQuery') && (view.genre || view.query)) return {};
    return view;
}

export function initialCollection() {
    const view = returningTo();
    return {...criteria(view), sort: view.sort || 'title', anchor: view.anchor, limit: pageSize};
}

export function setupCollections(initial, pick) {
    const grid = $('#collectionGrid');
    const count = $('#collectionCount');
    const more = $('#loadMore');
    const earlier = $('#loadEarlier');
    const shuffle = $('#collectionShuffle');
    const placeholder = $('#collectionEmpty');
    const sort = $('#collectionSort');
    const genre = $('#collectionGenre');
    const query = $('#collectionQuery');
    const tabs = $('.collections-tabs');
    const shelves = [...tabs.querySelectorAll('[data-shelf]')];
    const restored = returningTo();
    let shelf = restored.shelf || 'all';
    let start = 0;
    let pageRequest;

    function selection() {
        return {shelf, sort: sort.value, genre: genre?.value, query: query?.value.trim()};
    }

    function remember(anchor) {
        const collection = {...selection(), anchor, scope: library.scope};
        try { history.replaceState({collection}, ''); } catch { /* Safari and Firefox limit how often a page may save. */ }
        return criteria(collection);
    }

    function render(data, direction = '', anchor) {
        const cards = data.results.map(movie => libraryCard(movie, () => pick(movie.id, 'search', remember(movie.id))));
        if (direction === 'next') grid.append(...cards);
        else {
            start = data.offset;
            if (direction === 'previous') grid.prepend(...cards);
            else {
                grid.replaceChildren(...cards);
                grid.parentElement.scrollTop = 0;
            }
        }
        $('#savedCount').textContent = data.saved_count;
        count.textContent = moviesLabel(data.count);
        earlier.hidden = start === 0;
        more.hidden = start + grid.childElementCount >= data.count;
        if (shuffle) shuffle.disabled = !data.count;
        placeholder.hidden = !!data.count;
        if (!data.count) {
            const savedEmpty = shelf === 'saved' && !data.saved_count;
            const state = savedEmpty
                ? empty('No saved movies yet', 'Use the bookmark on a movie to save it here.', 'bookmark')
                : empty('No movies found', 'Try another genre or clear your search.', 'magnifying-glass');
            state.append(button('Browse all movies', 'action compact', () => {
                if (genre) genre.value = '';
                if (query) query.value = '';
                activate('all');
            }));
            placeholder.replaceChildren(state);
        }
        const target = anchor ? cards[data.results.findIndex(movie => movie.id === anchor)] : null;
        if (target) {
            $('.poster-link', target).focus({preventScroll: true});
            target.scrollIntoView({block: 'center'});
        } else if (direction && cards.length) {
            $('.poster-link', cards[0]).focus();
        }
    }

    async function refresh(direction = '', anchor) {
        pageRequest?.abort();
        pageRequest = new AbortController();
        const {signal} = pageRequest;
        remember();
        earlier.disabled = more.disabled = true;
        grid.setAttribute('aria-busy', 'true');
        try {
            const offset = direction === 'next' ? start + grid.childElementCount :
                direction === 'previous' ? Math.max(0, start - pageSize) : 0;
            const data = await discover({
                mode: 'browse', ...criteria(selection()), sort: sort.value, offset, anchor, limit: pageSize,
            }, signal);
            if (!signal.aborted) render(data, direction, anchor);
        } catch (err) {
            if (signal.aborted) return;
            if (direction) notify(err.message, true);
            else {
                grid.replaceChildren();
                count.textContent = 'Couldn’t load movies';
                placeholder.hidden = false;
                placeholder.replaceChildren(el('p', 'error-copy', err.message), button('Retry', 'action compact', () => refresh()));
                earlier.hidden = more.hidden = true;
                if (shuffle) shuffle.disabled = true;
            }
        } finally {
            if (!signal.aborted) {
                earlier.disabled = more.disabled = false;
                grid.setAttribute('aria-busy', 'false');
            }
        }
    }

    function activate(name, reload = true) {
        shelf = name;
        count.dataset.screenLabel = {
            saved: 'Saved', unwatched: 'Unwatched', short: '90 min or less', watched: 'Watch again',
        }[shelf] || 'Library';
        shelves.forEach(control => {
            control.setAttribute('aria-pressed', String(control.dataset.shelf === shelf));
            if (control.dataset.shelf === shelf) control.scrollIntoView({block: 'nearest', inline: 'nearest'});
        });
        if (reload) refresh();
    }
    shelves.forEach((control, index) => {
        control.onclick = () => activate(control.dataset.shelf);
        control.onkeydown = event => {
            const next = {ArrowLeft: (index + shelves.length - 1) % shelves.length,
                ArrowRight: (index + 1) % shelves.length, Home: 0, End: shelves.length - 1}[event.key];
            if (next === undefined) return;
            event.preventDefault();
            shelves[next].focus();
            shelves[next].click();
        };
    });
    function updateTabEdges() {
        tabs.classList.toggle('more-left', tabs.scrollLeft > 2);
        tabs.classList.toggle('more-right', tabs.scrollWidth - tabs.clientWidth - tabs.scrollLeft > 2);
    }
    tabs.addEventListener('scroll', updateTabEdges, {passive: true});
    new ResizeObserver(updateTabEdges).observe(tabs);
    document.fonts.ready.then(updateTabEdges);
    if (genre) {
        for (const name of library.facets.genres) genre.add(new Option(name, name));
        if (restored.genre) {
            if (!library.facets.genres.includes(restored.genre)) genre.add(new Option(restored.genre, restored.genre));
            genre.value = restored.genre;
        }
        query.value = restored.query || '';
        genre.onchange = () => refresh();
        query.oninput = debounce(() => refresh());
    }
    sort.value = restored.sort || 'title';
    sort.onchange = () => refresh();
    earlier.onclick = () => refresh('previous');
    more.onclick = () => refresh('next');
    $('#openGrid')?.addEventListener('click', () => remember());
    if (shuffle) shuffle.onclick = () => goToPick({...remember(), spin: '1'});
    document.addEventListener('saved-change', event => {
        $('#savedCount').textContent = event.detail.saved_count;
        if (shelf === 'saved') {
            const book = [...grid.querySelectorAll('[data-save]')].find(item => item.dataset.save === event.detail.id);
            const card = book?.closest('.poster-card');
            const neighbor = card?.nextElementSibling || card?.previousElementSibling;
            refresh('', neighbor?.querySelector('[data-save]')?.dataset.save);
        }
    });
    if (restored.shelf) activate(restored.shelf, false);
    render(initial, '', restored.anchor);
}
