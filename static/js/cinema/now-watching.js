import {$, api, flags, localTime, services} from './library.js';
import {movieDetails} from './details.js';
import {shareNowWatching} from './share.js';

window.nowWatchingData = null;
const card = $('#now_watching_card');
const details = $('#nowPlayingDetails');
let refresh;
let tick;
let request;
let socket;
let queued = false;
let failures = 0;
let disabled = false;
const noPoster = '/static/images/no_poster.jpg';

function progress() {
    const data = window.nowWatchingData;
    if (!data) return;
    const total = Number(data.total_seconds);
    const available = Number.isFinite(total) && total > 0;
    $('.nw-progress', card).hidden = !available;
    if (!available) {
        $('#nw_pct').textContent = '';
        $('#nw_time_left').textContent = '';
        $('#nw_ends').textContent = '';
        return;
    }
    const elapsed = data.status === 'PAUSED' ? data.position_seconds : (Date.now() - data.start) / 1000;
    const fraction = Math.max(0, Math.min(1, elapsed / total));
    const minutes = Math.ceil(Math.max(0, total - elapsed) / 60);
    $('#nw_progress_fill').value = fraction;
    $('#nw_pct').textContent = Math.round(fraction * 100) + '%';
    $('#nw_time_left').textContent = (minutes >= 60 ? Math.floor(minutes / 60) + 'h ' : '') +
        minutes % 60 + 'm left';
    $('#nw_ends').textContent = data.status === 'PAUSED' ? '' : 'ends ' + localTime(data.start + total * 1000);
}

function showArt(img, src, failed) {
    // Every poll renders again. Only new artwork may load, or a broken picture would be retried forever.
    if (img.dataset.art === src) return;
    img.dataset.art = src;
    img.onerror = () => failed(img);
    img.src = src;
}

function render(data) {
    clearInterval(tick);
    window.nowWatchingData = null;
    card.hidden = !data.active || !data.title;
    if (card.hidden) return;
    const now = Date.now();
    const start = Number.isFinite(data.position_seconds) ? now - data.position_seconds * 1000 :
        Date.parse(data.start_time) || now;
    window.nowWatchingData = {...data, start, position_seconds: Math.max(0, (now - start) / 1000)};
    card.dataset.status = data.status || 'PLAYING';
    const label = {PAUSED: 'Paused', ENDING: 'Ending'}[data.status] || 'Now watching';
    if ($('#nw_label').textContent !== label) $('#nw_label').textContent = label;
    $('#nw_title').textContent = data.title + (data.year ? ' (' + data.year + ')' : '');
    $('#nw_service').textContent = services[data.service] || data.service || '';
    $('#nw_user').textContent = data.username || '';
    showArt($('#nw_poster'), data.poster_proxy || data.poster || noPoster, img => {
        if (img.getAttribute('src') !== noPoster) img.src = noPoster;
    });
    const backdrop = $('#nw_backdrop');
    backdrop.hidden = !data.backdrop_proxy;
    if (data.backdrop_proxy) showArt(backdrop, data.backdrop_proxy, img => { img.hidden = true; });
    details.disabled = !/^[1-9]\d*$/.test(data.tmdb_id);
    details.onclick = () => {
        if (!details.disabled) movieDetails({id: data.tmdb_id, title: data.title, in_progress: true}, null);
    };
    progress();
    if (data.status !== 'PAUSED') tick = setInterval(progress, 1000);
}

function pause() {
    request?.abort();
    request = null;
    queued = false;
    socket?.disconnect();
    clearTimeout(refresh);
    clearInterval(tick);
}

async function poll() {
    if (disabled || document.hidden) return;
    if (request) {
        queued = true;
        return;
    }
    clearTimeout(refresh);
    request = new AbortController();
    const {signal} = request;
    try {
        const data = await api('/api/now_playing', {signal, timeout: 10000});
        if (signal.aborted) return;
        failures = 0;
        disabled = data.card_enabled === false;
        render(data);
    } catch (error) {
        if (signal.aborted) return;
        // Keep the last confirmed state through brief service interruptions.
        // Drop it immediately if the session changed or access was revoked.
        if (++failures >= 3 || [401, 403, 409].includes(error.status)) render({active: false});
    }
    request = null;
    if (disabled) return pause();
    refresh = setTimeout(poll, queued ? 0 : failures >= 3 ? 12000 : 3000);
    queued = false;
}

function resume() {
    if (disabled || document.hidden) return;
    socket?.connect();
    poll();
}

if (card && flags.nowWatching) {
    $('#nw_share_btn').addEventListener('click', () => {
        if (window.nowWatchingData) shareNowWatching(window.nowWatchingData);
    });
    // Socket events can be partial and can refer to a different poster user.
    // Only the viewer-scoped endpoint supplies display and share data.
    if (window.io) {
        socket = window.io({autoConnect: false, transports: ['websocket']});
        socket.on('now_playing_update', poll);
    }
    window.addEventListener('pagehide', pause);
    window.addEventListener('pageshow', event => { if (event.persisted) resume(); });
    document.addEventListener('visibilitychange', () => document.hidden ? pause() : resume());
    window.addEventListener('play-started', poll);
    resume();
}
