import {$, api, button, el, empty, flags, icon, library, link, loadPanel, notify, panel, parameters, services} from './library.js';

function webPlayer(info, movieId) {
    if (!info || info.service !== library.service || !/^https?:\/\//i.test(info.url)) return;
    const url = new URL(info.url);
    if (url.username || url.password) return;
    url.pathname = url.pathname.replace(/\/+$/, '') + '/web/index.html';
    url.search = '';
    const id = encodeURIComponent(movieId);
    if (info.service === 'plex' && info.machineId) {
        url.hash = '!/server/' + encodeURIComponent(info.machineId) + '/details?key=/library/metadata/' + id;
    } else if (info.service === 'jellyfin') {
        url.hash = '!/details?id=' + id;
    } else if (info.service === 'emby' && info.systemId) {
        url.hash = '!/item?id=' + id + '&serverId=' + encodeURIComponent(info.systemId);
    } else return;
    const entry = link('Open in ' + services[info.service], url.href, 'movie-row web-player');
    entry.prepend(icon('globe'));
    entry.append(icon('arrow-up-right-from-square'));
    return entry;
}

// A catalog entry has a local ID. A film from a collection can have only its
// TMDb ID, so resolve the viewer's edition before offering any player.
export function showFilmClients(film) {
    showClients({
        id: film.library_id, tmdb_id: film.id, title: film.title,
        emby_internal_id: film.web_id || film.emby_internal_id,
    });
}

// Waking a TV can take most of a minute. Replace the list with the current step
// and return a function that brings the list back.
function showProgress(content, text, hint) {
    const status = el('div', 'start-progress');
    const label = el('strong', '', text);
    const copy = el('span');
    const spinner = icon('spinner');
    spinner.classList.add('fa-spin');
    status.setAttribute('role', 'status');
    copy.append(label);
    if (hint) copy.append(el('small', 'muted', hint));
    status.append(spinner, copy);
    content.prepend(status);
    content.classList.add('starting');
    return {label, restore() {
        status.remove();
        content.classList.remove('starting');
    }};
}

export function showClients(movie) {
    const view = panel('Watch on a device');
    const {content, signal, dialog} = view;
    loadPanel(view, async () => {
        const {title} = movie;
        let {id: movieId, emby_internal_id: webId} = movie;
        if (!movieId) {
            const edition = await api('/api/library/resolve/' + encodeURIComponent(movie.tmdb_id) +
                '?' + parameters({scope: library.scope}), {signal});
            movieId = edition.movie_id;
            webId = edition.web_id;
        }
        const lookup = library.service === 'emby' && !webId ? '?movie_id=' + encodeURIComponent(movieId) : '';
        const web = api('/api/web_client_info' + lookup, {signal})
            .then(info => webPlayer(info, webId || info.web_id || movieId)).catch(() => null);
        const clients = await api('/clients?' + parameters({scope: library.scope}), {signal});
        web.then(entry => { if (!signal.aborted && entry) content.append(entry); });
        if (!clients.length) {
            const server = services[library.service];
            const state = empty('No players found', 'Open ' + server + ' on your TV or player and make sure it’s connected to the same network.', 'display');
            state.append(button('Check again', 'action compact', () => {
                dialog.close();
                showClients(movie);
            }, 'rotate'));
            content.replaceChildren(state);
            return;
        }
        content.replaceChildren(el('p', 'muted', title));
        for (const client of clients) {
            const row = button(client.title, 'movie-row', async () => {
                const appleTv = client.id === 'apple_tv';
                const progress = showProgress(content, 'Starting on ' + client.title + '…',
                    appleTv ? 'This can take up to a minute if the TV was off.' : '');
                const poll = appleTv && setInterval(() => api('/api/play_status', {signal}).then(status => {
                    if (status.progress) progress.label.textContent = status.progress;
                }).catch(() => {}), 1500);
                try {
                    const result = await api('/play_movie/' + encodeURIComponent(client.id), {
                        body: {movie_id: String(movieId), scope: library.scope}, timeout: 75000,
                    });
                    if (result.status !== 'playing') throw new Error(result.error || 'Couldn’t start playback.');
                    dialog.close();
                    notify('Playing on ' + client.title);
                    window.dispatchEvent(new Event('play-started'));
                    if (flags.tracking !== 'none') {
                        setTimeout(() => api('/api/tracking/sync', {body: {}}).catch(() => {}), 30000);
                    }
                } catch (err) {
                    progress.restore();
                    content.querySelector('.error-copy')?.remove();
                    if (dialog.open) {
                        const message = el('p', 'error-copy', err.message);
                        message.setAttribute('role', 'alert');
                        content.prepend(message);
                        row.focus();
                    } else notify(err.message, true);
                } finally {
                    clearInterval(poll);
                }
            }, 'display');
            row.append(icon('play'));
            content.append(row);
        }
    });
}

export async function setupDevices() {
    const control = $('#btn_power');
    if (!control) return;
    const devices = await api('/devices').catch(() => []);
    if (!devices.length) return;
    control.hidden = false;
    control.onclick = () => {
        const {content, dialog} = panel('Power on a device');
        for (const device of devices) {
            const row = button(device.displayName, 'movie-row', async () => {
                const progress = showProgress(content, 'Turning on ' + device.displayName + '…');
                try {
                    const response = await api('/turn_on_device/' + encodeURIComponent(device.name), {
                        body: {scope: library.scope}, timeout: 60000,
                    });
                    if (response.status === 'error') throw new Error(response.message || response.error);
                    dialog.close();
                    notify('Power command sent to ' + device.displayName);
                } catch (err) {
                    notify(err.message, true);
                    progress.restore();
                    row.focus();
                }
            }, 'power-off');
            content.append(row);
        }
    };
}

export function trailer(movie) {
    const view = panel(movie.title + ' · Trailer', 'video');
    const {content, signal} = view;
    loadPanel(view, async () => {
        let key = movie.trailer;
        if (!key && movie.year) {
            const path = '/api/youtube_trailer?' + parameters({title: movie.title, year: movie.year});
            const url = await api(path, {text: true, signal}).catch(() => '');
            key = url.match(/\/embed\/([A-Za-z0-9_-]{11})/)?.[1];
        }
        if (signal.aborted) return;
        if (!key || !/^[A-Za-z0-9_-]{11}$/.test(key)) {
            const state = empty('No trailer found', 'Try searching for the trailer on YouTube.', 'film');
            const query = [movie.title, movie.year, 'trailer'].filter(Boolean).join(' ');
            state.append(link('Search YouTube', 'https://www.youtube.com/results?search_query=' + encodeURIComponent(query), 'action compact'));
            content.replaceChildren(state);
            return;
        }
        const iframe = el('iframe');
        iframe.title = movie.title + ' trailer';
        iframe.allowFullscreen = true;
        iframe.allow = 'autoplay; encrypted-media; picture-in-picture';
        iframe.src = 'https://www.youtube-nocookie.com/embed/' + key + '?autoplay=1';
        content.replaceChildren(iframe, link('Open on YouTube', 'https://www.youtube.com/watch?v=' + key, 'text-btn'));
    });
}
