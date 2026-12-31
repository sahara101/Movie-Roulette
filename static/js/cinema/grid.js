import {$, button, discover, el, empty, flags, library, libraryCard, moviesLabel, panel} from './library.js';
import {movieDetails} from './details.js';
import {showClients} from './playback.js';

export function setupGrid(initial) {
    const grid = $('#randomGrid');
    const pane = grid.closest('.pane-results');
    const form = $('#gridFilters');
    const count = $('#gridCount');
    const shuffle = $('#shuffleGrid');
    const reset = $('#resetGrid');
    const message = $('#gridMessage');
    let batch;
    let request;
    let includeWatched = false;

    function poster(movie) {
        const card = libraryCard(movie, () => {
            movieDetails({...movie, id: movie.tmdb_id, library_id: movie.id}, null, {fromResults: true});
        });
        const open = $('.poster-link', card);
        open.setAttribute('aria-haspopup', 'dialog');
        open.setAttribute('aria-label', 'Details for ' + movie.title);
        $('.card-sub', card).textContent = [movie.year, movie.contentRating].filter(Boolean).join(' · ');
        if (flags.watch) {
            const watch = button('', 'grid-play', () => showClients(movie), 'play');
            watch.setAttribute('aria-label', (movie.watched ? 'Rewatch ' : 'Watch ') + movie.title);
            watch.title = 'Watch ' + movie.title;
            card.append(watch);
        }
        return card;
    }

    // Only attach complete rows. Keep this shuffle stable when a screen rotates.
    function fit() {
        if (!batch?.results.length) return;
        const style = getComputedStyle(grid);
        const columns = style.gridTemplateColumns.split(' ').length;
        const gap = parseFloat(style.rowGap);
        const top = grid.getBoundingClientRect().top + window.scrollY;
        const bottom = parseFloat(getComputedStyle(document.body).paddingBottom);
        const available = document.documentElement.hasAttribute('data-duo')
            ? pane.clientHeight - parseFloat(getComputedStyle(pane).paddingBlockStart) - 8
            : (window.visualViewport?.height || innerHeight) - top - bottom - 16;
        const row = grid.firstElementChild.getBoundingClientRect().height;
        const rows = Math.max(1, Math.floor((available + gap) / (row + gap)));
        const size = Math.min(rows * columns, batch.results.length);
        while (grid.childElementCount > size) grid.lastElementChild.remove();
        for (const movie of batch.results.slice(grid.childElementCount, size)) grid.append(poster(movie));
        const text = size === batch.count ? moviesLabel(size) : size + ' of ' + moviesLabel(batch.count);
        if (count.textContent !== text) count.textContent = text;
    }

    function render(data) {
        batch = data;
        message.hidden = !!data.count;
        shuffle.disabled = data.count < 2;
        if (data.count) {
            grid.replaceChildren(poster(data.results[0]));
            fit();
        } else {
            grid.replaceChildren();
            count.textContent = '0 movies';
            const state = empty(data.total ? 'No matching movies' : 'No movies in this library',
                data.total ? 'Try another selection.' : 'Check the connection and selected libraries.');
            if (data.total) {
                state.append(button('Show all movies', 'action compact', () => {
                    if (form) {
                        form.reset();
                        form.elements.watch_status.value = 'all';
                    } else includeWatched = true;
                    refresh();
                }));
            }
            message.replaceChildren(state);
        }
    }

    async function refresh(reshuffle = false) {
        request?.abort();
        request = new AbortController();
        const {signal} = request;
        const filters = form ? Object.fromEntries(new FormData(form)) : {watch_status: includeWatched ? 'all' : 'unwatched'};
        if (reset) reset.hidden = ![...form.elements].some(control => control.selectedIndex > 0);
        const recent = reshuffle ? batch.results.slice(0, grid.childElementCount).map(movie => movie.id) : [];
        grid.setAttribute('aria-busy', 'true');
        shuffle.setAttribute('aria-busy', 'true');
        shuffle.disabled = true;
        message.hidden = true;
        try {
            const data = await discover({mode: 'grid', ...filters, recent}, signal);
            if (!signal.aborted) render(data);
        } catch (error) {
            if (signal.aborted) return;
            batch = null;
            grid.replaceChildren();
            count.textContent = 'Couldn’t load movies';
            message.hidden = false;
            message.replaceChildren(el('p', 'error-copy', error.message),
                button('Try again', 'action compact', () => refresh()));
        } finally {
            if (!signal.aborted) {
                grid.removeAttribute('aria-busy');
                shuffle.removeAttribute('aria-busy');
            }
        }
    }

    if (form) {
        for (const key of ['genres', 'years', 'pg_ratings']) {
            const picker = form.elements[key];
            for (const value of library.facets[key]) picker.add(new Option(value, value));
        }
        // Short screens use the same controls in a dialog. Moving the form
        // preserves selection, even if the device rotates with it open.
        const toggle = $('#gridFilterButton');
        const summary = $('.grid-summary');
        toggle.onclick = () => {
            const {content, dialog} = panel('Filter random movies', 'grid-filter-panel');
            const actions = el('div', 'actions');
            actions.append(reset, button('Done', 'action primary', () => dialog.close()));
            content.append(form, actions);
            dialog.addEventListener('close', () => {
                summary.before(form);
                summary.append(reset);
                fit();
            }, {once: true});
            form.elements.watch_status.focus();
        };
        form.onchange = () => refresh();
        reset.onclick = () => {
            form.reset();
            (form.getClientRects().length ? form.elements.watch_status : toggle).focus();
            refresh();
        };
    }
    shuffle.onclick = () => refresh(true);
    document.addEventListener('saved-change', event => {
        const movie = batch?.results.find(item => item.id === event.detail.id);
        if (movie) movie.saved = event.detail.saved;
    });
    render(initial);
    // Adding or removing a row changes the observed grid's own height.
    // Defer those writes until after observer delivery and coalesce the
    // viewport and layout events produced by the same rotation.
    let frame;
    function scheduleFit() {
        if (frame) return;
        frame = requestAnimationFrame(() => {
            frame = null;
            fit();
        });
    }
    const observer = new ResizeObserver(scheduleFit);
    observer.observe(grid);
    observer.observe(pane);
    observer.observe($('.grid-tools'));
    window.addEventListener('screen-layout', scheduleFit);
    window.addEventListener('resize', scheduleFit);
    window.visualViewport?.addEventListener('resize', scheduleFit);
    document.fonts.ready.then(scheduleFit);
}
