import {$, debounce, discover, el, icon, library, localTime, moviesLabel, notify} from './library.js';
import {groupLabel, watchTogether} from '../watch-together.js';

export function defaultFilters() {
    return {watch_status: 'unwatched', max_runtime: '0', genres: [], years: [], pg_ratings: []};
}

export function readSelection(params) {
    const filters = defaultFilters();
    for (const key of Object.keys(filters)) {
        if (params.has(key)) filters[key] = Array.isArray(filters[key]) ? params.getAll(key) : params.get(key);
    }
    if (params.get('partner_username') && ['library', 'watchlist'].includes(params.get('partner_mode'))) {
        filters.partner_username = params.getAll('partner_username');
        filters.partner_mode = params.get('partner_mode');
    }
    if (params.get('saved') === '1') filters.saved = '1';
    if (params.get('query')) filters.query = params.get('query');
    return filters;
}

function minutesLeft(deadline) {
    return Math.max(0, Math.min(1440, Math.floor((deadline - Date.now()) / 60000)));
}

// An expired deadline should block a shuffle, but never a deliberate selection.
export function withoutExpiredTime(filters) {
    const {finish_at, ...remaining} = filters;
    return finish_at && !minutesLeft(finish_at) ? remaining : filters;
}

// Only the available runtime goes to the server. Keep a fixed local deadline
// through subsequent shuffles so picking a film later still fits the evening.
export function filterQuery(filters) {
    const {finish_at, partner_name, ...query} = filters;
    if (finish_at) {
        query.max_runtime = minutesLeft(finish_at);
        if (!query.max_runtime) throw new Error('Your finish time has passed. Choose another time in Filters.');
    }
    return query;
}

function inputChoices(container, name, entries) {
    container.replaceChildren(...entries.map(entry => {
        const label = el('label', 'choice');
        const input = el('input');
        input.type = 'checkbox';
        input.name = name;
        input.value = entry;
        label.append(input, String(entry));
        return label;
    }));
    (container.closest('fieldset, details')).hidden = !entries.length;
}

// Move one button, including its active count and keyboard shortcut. On small
// displays the toolbar stays in reach when the suggestions scroll.
function placeFilterButton() {
    const control = $('#filterButton');
    if (!control) return;
    const toolbar = document.documentElement.hasAttribute('data-pwa-layout') || matchMedia('(max-width: 960px)').matches;
    const picked = document.body.classList.contains('has-movie');
    const parent = $(toolbar ? '.mr-tools' : picked ? '.shelf-actions' : '#welcome form');
    if (control.parentElement === parent) return;
    const focused = document.activeElement === control;
    control.className = toolbar ? 'mr-icon mr-filter' : picked ? 'action compact' : 'action';
    const before = toolbar ? $('#previousPick', parent) || $('#moreActions') : picked ? $('[data-scroll]', parent) : null;
    parent.insertBefore(control, before);
    if (focused) control.focus({preventScroll: true});
}

export function setupFilters(getActive, submit) {
    const form = $('#filters');
    const dialog = $('#filterDialog');
    if (!form) return;
    let lastFacets;
    let counter;
    let deadline;
    let ticking;
    const clock = $('#finishTime');
    const hint = $('#finishHint');

    const together = $('#together') && watchTogether($('#together'));

    function refreshHint() {
        if (!deadline) {
            hint.textContent = '';
            return;
        }
        const tomorrow = new Date(deadline).toDateString() !== new Date().toDateString();
        const minutes = minutesLeft(deadline);
        hint.textContent = minutes ? (tomorrow ? 'Tomorrow · ' : '') + minutes + ' min left' : 'Choose a later time';
    }

    function fields() {
        const filters = readSelection(new FormData(form));
        if (deadline) filters.finish_at = deadline;
        Object.assign(filters, together?.value());
        // Keep a Library selection until the user resets filters.
        for (const key of ['saved', 'query']) {
            if (form.dataset[key]) filters[key] = form.dataset[key];
        }
        return filters;
    }

    function pending() {
        counter?.abort();
        $('#applyFilter').disabled = true;
        $('#applyFilter').textContent = 'Counting…';
        for (const details of form.querySelectorAll('details')) {
            const count = details.querySelectorAll('input:checked').length;
            $('summary span', details).textContent = count ? '(' + count + ')' : '';
        }
    }

    async function countMatches() {
        if (!dialog.open) return;
        counter = new AbortController();
        const {signal} = counter;
        const apply = $('#applyFilter');
        try {
            if (deadline && !minutesLeft(deadline)) {
                apply.disabled = true;
                apply.textContent = 'Choose a later time';
                return;
            }
            const filters = fields();
            const request = people => discover({...filterQuery({...filters, ...people}), mode: 'count'}, signal);
            const result = await (filters.partner_username || together?.blocked
                ? together.count(request, filters.watch_status, signal) : request());
            if (signal.aborted) return;
            apply.disabled = !result.count;
            apply.textContent = result.count === 0 ? 'No matches' :
                result.count === 1 ? 'Show 1 movie' : 'Pick from ' + moviesLabel(result.count);
        } catch (err) {
            if (signal.aborted) return;
            apply.textContent = 'Pick a movie';
            apply.disabled = false;
            notify(err.message, true);
        }
    }
    const delayedCount = debounce(countMatches, 140);

    function updateChoices(filters) {
        const facets = library.facets.by_status?.[filters.watch_status] || library.facets;
        if (facets === lastFacets) return;
        for (const [selector, name] of [['#genreSelect', 'genres'], ['#yearSelect', 'years'], ['#pgRatingSelect', 'pg_ratings']]) {
            const choices = $(selector);
            inputChoices(choices, name, facets[name]);
            for (const input of choices.querySelectorAll('input')) input.checked = filters[name].includes(input.value);
        }
        lastFacets = facets;
    }

    function open(group = false) {
        if (!library.facets) return notify('Your library is still loading.');
        const filters = getActive();
        updateChoices(filters);
        deadline = filters.finish_at || null;
        const end = new Date(deadline);
        clock.value = deadline ? [end.getHours(), end.getMinutes()].map(n => String(n).padStart(2, '0')).join(':') : '';
        refreshHint();
        for (const input of form.querySelectorAll('input[name]')) {
            const values = filters[input.name];
            input.checked = Array.isArray(values) ? values.includes(input.value) :
                input.value === values && !(deadline && input.name === 'max_runtime');
        }
        form.dataset.saved = filters.saved || '';
        form.dataset.query = filters.query || '';
        for (const details of form.querySelectorAll('details')) details.open = Boolean($('input:checked', details));
        $('#filterTitle').textContent = group ? 'Watch together' : 'Filter your picks';
        dialog.showModal();
        const loading = together?.open(filters);
        loading?.then(() => {
            if (!dialog.open) return;
            if (group) together.focus();
            pending();
            countMatches();
        });
        if (group && !loading) together.focus();
        ticking = setInterval(() => {
            if (!deadline) return;
            const before = hint.textContent;
            refreshHint();
            if (before !== hint.textContent) {
                pending();
                countMatches();
            }
        }, 10000);
        dialog.scrollTop = 0;
        pending();
        countMatches();
    }

    $('#filterButton').addEventListener('click', () => open());
    for (const control of document.querySelectorAll('#togetherButton, #withPeople')) {
        control.addEventListener('click', () => open(true));
    }
    window.addEventListener('screen-layout', placeFilterButton);
    placeFilterButton();
    dialog.addEventListener('close', () => {
        counter?.abort();
        clearInterval(ticking);
    });
    form.addEventListener('change', event => {
        if (event.target.name === 'watch_status') updateChoices(fields());
        if (event.target === clock) {
            if (clock.value) {
                const end = new Date();
                const [hours, minutes] = clock.value.split(':').map(Number);
                end.setHours(hours, minutes, 0, 0);
                if (end.getTime() <= Date.now()) end.setDate(end.getDate() + 1);
                deadline = end.getTime();
                form.querySelectorAll('[name=max_runtime]').forEach(item => { item.checked = false; });
            } else {
                deadline = null;
                $('[name=max_runtime]', form).checked = true;
            }
        } else if (event.target.name === 'max_runtime') {
            deadline = null;
            clock.value = '';
        }
        refreshHint();
        pending();
        delayedCount();
    });
    $('#clearFilter').addEventListener('click', () => {
        form.reset();
        updateChoices(defaultFilters());
        together?.clear();
        deadline = null;
        refreshHint();
        delete form.dataset.saved;
        delete form.dataset.query;
        pending();
        countMatches();
    });
    form.addEventListener('submit', event => {
        event.preventDefault();
        if ($('#applyFilter').disabled) return;
        dialog.close();
        submit(fields());
    });
}

export function showFilters(filters, change) {
    placeFilterButton();
    const group = $('#withPeople');
    if (group) {
        group.hidden = !filters.partner_username;
        $('span', group).textContent = group.hidden ? '' : groupLabel(filters);
    }
    const active = $('#activeFilters');
    if (!active) return;
    active.replaceChildren();
    function chip(key, label, value) {
        const item = el('button', 'choice selected', label);
        item.append(icon('xmark'));
        item.setAttribute('aria-label', 'Remove filter ' + label);
        item.addEventListener('click', () => {
            const next = {...filters};
            if (key === 'partner_username') {
                delete next.partner_username;
                delete next.partner_mode;
                delete next.partner_name;
            } else if (value !== undefined) next[key] = filters[key].filter(entry => entry !== value);
            else if (['saved', 'query', 'finish_at'].includes(key)) delete next[key];
            else next[key] = defaultFilters()[key];
            change(next);
        });
        active.append(item);
    }
    if (filters.partner_username) chip('partner_username', groupLabel(filters));
    if (filters.saved) chip('saved', 'Saved');
    if (filters.query) chip('query', '“' + filters.query + '”');
    if (filters.watch_status !== 'unwatched') chip('watch_status', filters.watch_status === 'all' ? 'All movies' : 'Watched');
    if (filters.finish_at) chip('finish_at', 'Finish by ' + localTime(filters.finish_at));
    else if (Number(filters.max_runtime)) chip('max_runtime', 'Up to ' + filters.max_runtime + ' min');
    for (const key of ['genres', 'years', 'pg_ratings']) {
        for (const value of filters[key]) chip(key, value, value);
    }
    active.hidden = !active.childElementCount;
    const count = $('#filterCount');
    if (count) {
        count.textContent = active.childElementCount;
        count.hidden = active.hidden;
        count.parentElement.setAttribute('aria-label', active.hidden ? 'Filters' : 'Filters, ' + count.textContent + ' active');
    }
}
