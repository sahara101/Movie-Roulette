// Who is watching, and which movies suit everyone. Shared by the Cinema and Modern filters.
const sources = {
    library: {
        id: 'library_id',
        label: status => ({unwatched: 'Nobody has seen it', watched: 'Everyone has seen it'})[status] || 'Any movie in the library',
        missing: names => 'Movie Roulette can’t tell what ' + names + ' watched until they sign in here.',
    },
    watchlist: {
        id: 'watchlist_id',
        label: () => 'On everyone’s watchlist',
        missing: names => 'There’s no Plex watchlist to compare for ' + names + '.',
    },
};
const retry = 'Try again';

export function joinNames(names) {
    if (names.length < 2) return names.join('');
    return names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1];
}

/** "With Ari and Sam". A saved pick can outlive the names it was made with. */
export function groupLabel(filters) {
    const names = [].concat(filters.partner_name || []);
    return names.length ? 'With ' + joinNames(names) : 'Watching together';
}

function create(tag, className, text = '') {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = text;
    return element;
}

async function loadPartners() {
    const response = await fetch('/api/plex/watch_partners', {headers: {Accept: 'application/json'}, cache: 'no-store'});
    if (!response.ok) throw new Error('No partner list');
    return response.json();
}

/**
 * Build the picker inside root. Its inputs send the usual change events.
 * value() has the query for the chosen group, or null when watching alone.
 */
export function watchTogether(root) {
    const people = create('div', 'together-people');
    const choices = create('div', 'together-sources');
    const hint = create('p', 'together-hint');
    hint.setAttribute('role', 'status');
    choices.setAttribute('role', 'radiogroup');
    choices.setAttribute('aria-label', 'Pick from');
    root.append(people, choices, hint);

    let partners;
    let loading;
    let failed = false;
    let friendsMissing = false;
    let selected = [];
    let mode = 'library';
    let status = 'unwatched';
    let results = {};
    // A saved group applies before, or even without, the list of names.
    let restored = null;

    const usable = key => selected.every(person => person[sources[key].id]);
    const active = () => [mode, ...Object.keys(sources)].find(usable);

    const rows = Object.fromEntries(Object.keys(sources).map(key => {
        const row = create('label', 'together-source');
        const input = create('input');
        const count = create('span', 'together-count');
        input.type = 'radio';
        input.name = 'together_source';
        input.value = key;
        input.addEventListener('change', () => { mode = key; });
        row.append(input, create('span', 'together-label'), count);
        choices.append(row);
        return [key, {row, input, count, label: row.children[1]}];
    }));

    function chip(person) {
        const label = create('label', 'together-person');
        const input = create('input');
        const face = create('span', 'together-face', Array.from(person.display_name)[0].toUpperCase());
        face.setAttribute('aria-hidden', 'true');
        input.type = 'checkbox';
        input.checked = selected.includes(person);
        input.addEventListener('change', () => {
            selected = partners.filter(entry => entry === person ? input.checked : selected.includes(entry));
            results = {};
            render();
        });
        label.append(input, face, create('span', 'together-name', person.display_name));
        return label;
    }

    function explain() {
        if (loading) return ['Loading people…'];
        if (failed) return ['Couldn’t load the people you can add.', retry];
        if (!partners) return [''];
        const offline = friendsMissing ? 'Plex didn’t answer, so friends may be missing.' : '';
        if (!partners.length) {
            return offline ? [offline, retry] : ['Nobody to add yet. Your Plex friends and people who sign in here appear in this list.'];
        }
        if (!selected.length) return offline ? [offline, retry] : ['Choose who’s joining you.'];
        const current = active();
        const result = results[current];
        if (result?.error) return [result.error];
        if (result?.count === 0) {
            const owners = (result.empty_watchlists || []).map(id => id === 'me' ? 'your' :
                selected.find(person => String(person.watchlist_id) === id)?.display_name + '’s');
            if (owners.length) {
                const text = joinNames(owners) + (owners.length > 1 ? ' watchlists are' : ' watchlist is') + ' empty or private.';
                return [text[0].toUpperCase() + text.slice(1)];
            }
            if (result.shared) return ['Some movies suit all of you, but none match your other filters.'];
            return [current === 'library' ? 'No movie in the library suits all of you.' : 'No movie in the library is on everyone’s watchlist.'];
        }
        return Object.keys(sources).filter(key => !usable(key)).map(key => sources[key].missing(
            joinNames(selected.filter(person => !person[sources[key].id]).map(person => person.display_name))));
    }

    function render() {
        const current = active();
        choices.hidden = !selected.length;
        for (const [key, {row, input, count, label}] of Object.entries(rows)) {
            const result = results[key];
            input.disabled = !usable(key);
            input.checked = key === current;
            row.classList.toggle('unavailable', input.disabled);
            label.textContent = sources[key].label(status);
            count.textContent = input.disabled || result?.error ? '–' : result ? result.count.toLocaleString() : '…';
        }
        const lines = explain();
        const again = lines[lines.length - 1] === retry && lines.pop();
        hint.textContent = lines.join(' ');
        if (again) {
            const control = create('button', 'together-retry', retry);
            control.type = 'button';
            control.addEventListener('click', () => {
                restored = value();
                selected = [];
                partners = null;
                load();
            });
            hint.append(' ', control);
        }
    }

    function load() {
        if (partners || loading) return loading;
        failed = false;
        loading = loadPartners().then(data => {
            partners = data.partners;
            friendsMissing = data.friends_unavailable;
        }).catch(() => {
            failed = true;
        }).finally(() => {
            loading = null;
            if (partners && restored) apply(restored);
            people.replaceChildren(...(partners || []).map(chip));
            render();
        });
        render();
        return loading;
    }

    function apply(filters) {
        mode = filters.partner_mode || 'library';
        const ids = [].concat(filters.partner_username || []);
        if (!partners) {
            restored = ids.length ? filters : null;
            selected = [];
            return;
        }
        restored = null;
        selected = partners.filter(person => ids.includes(String(person[sources[mode].id])));
    }

    function value(key = active()) {
        if (restored) {
            const {partner_username, partner_mode, partner_name} = restored;
            return {partner_username, partner_mode, partner_name};
        }
        if (!selected.length || !key) return null;
        return {
            partner_username: selected.map(person => String(person[sources[key].id])),
            partner_mode: key,
            partner_name: selected.map(person => person.display_name),
        };
    }

    return {
        value,
        /** True once people are chosen who share no source to pick from. */
        get blocked() { return Boolean(selected.length) && !active(); },
        /** Show a saved group, and load the names the first time or after a failure. */
        open(filters = {}) {
            apply(filters);
            results = {};
            people.replaceChildren(...(partners || []).map(chip));
            render();
            return load();
        },
        clear() { this.open(); },
        focus() { people.querySelector('input')?.focus(); },
        /** Count both sources with the same filters. Resolves with the one in use. */
        async count(request, watchStatus, signal) {
            if (status !== watchStatus) results = {};
            status = watchStatus;
            render();
            if (restored) return request(value());
            const group = selected;
            const counts = Object.keys(sources).filter(key => group.length && usable(key)).map(async key => {
                let result;
                try {
                    result = await request(value(key));
                } catch (error) {
                    result = {count: 0, error: error.message};
                }
                if (!signal?.aborted && group === selected) {
                    results[key] = result;
                    render();
                }
                return [key, result];
            });
            const current = active();
            // The library answers at once. Don't hold it back while Plex compares watchlists.
            const [, result] = await (counts[Object.keys(sources).filter(usable).indexOf(current)] || [null, {count: 0}]);
            return result;
        },
    };
}
