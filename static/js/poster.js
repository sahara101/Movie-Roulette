const posterContainer = document.getElementById('posterContainer');
const progressBar = document.getElementById('progress-bar');
const startTimeElement = document.getElementById('start-time');
const endTimeElement = document.getElementById('end-time');
const playbackStatusElement = document.getElementById('playback-status');
const posterImage = document.getElementById('poster-image');
const rotatingInfoItemElement = document.getElementById('rotatingInfoItem');
const customTextContainer = document.getElementById('custom-text-container');
const customText = document.getElementById('custom-text');
const posterLogo = document.getElementById('poster-logo');
const cinemaOverlayTop = document.getElementById('cinemaOverlayTop');
const cinemaOverlayBottom = document.getElementById('cinemaOverlayBottom');
const directorText = document.getElementById('directorText');
const posterBackdrop = document.getElementById('posterBackdrop');
const taglineText = document.getElementById('taglineText');
const cinemaCast = document.getElementById('cinemaCast');
const cinemaTechInfo = document.getElementById('cinemaTechInfo');
let startTime = startTimeFromServer;
let currentStatus = 'UNKNOWN';
let playbackInterval;
let playbackRequest;
let posterTransition;
let configuredTimezone;
let infoRotationInterval;
let infoTransition;
let currentInfoIndex = 0;
const infoItems = [];
let currentPlaybackPositionSeconds = 0;

if (posterBackdrop) {
    posterImage.addEventListener('load', function() {
        posterBackdrop.style.backgroundImage = `url('${posterImage.src}')`;
    });
    if (posterImage.complete && posterImage.naturalWidth > 0) {
        posterBackdrop.style.backgroundImage = `url('${posterImage.src}')`;
    }
}

const socket = window.io?.('/poster');
let reconnecting = false;
let checkingPoster = false;

// Reconcile a missed movie change after standby or when WebSockets are unavailable.
// The poster endpoint has its own authorized users, separate from the personal card.
async function checkCurrentPoster() {
    if (checkingPoster || document.hidden) return;
    checkingPoster = true;
    const before = movieId;
    try {
        const response = await fetch('/current_poster', {cache: 'no-store'});
        if (!response.ok || response.redirected) return;
        const data = await response.json();
        if (before === movieId && 'movie_id' in data && String(data.movie_id) !== String(movieId)) {
            location.reload();
        }
    } catch {
        // Keep showing the last confirmed poster while the connection recovers.
    } finally {
        checkingPoster = false;
    }
}

socket?.on('connect', () => {
    if (reconnecting) {
        checkCurrentPoster();
        fetchTimezoneConfig();
        fetchPlaybackState();
    }
    reconnecting = false;
});
socket?.on('disconnect', reason => {
    reconnecting = true;
    if (reason === 'io server disconnect') socket.connect();
});
setInterval(() => { if (!socket?.connected) checkCurrentPoster(); }, 10000);

function cancelPosterTransition() {
    clearTimeout(posterTransition);
    posterImage.onload = null;
    posterImage.onerror = null;
    posterImage.style.opacity = '1';
}

function showPlayback(position) {
    cancelPosterTransition();
    isDefaultPoster = false;
    posterContainer.classList.remove('screensaver', 'default-poster', 'cinema-info');
    customTextContainer.style.display = 'none';
    updateProgress(position);
    setupInfoRotation();
    updatePlaybackStatus('PLAYING');
    updateTimes(startTime, currentPlaybackPositionSeconds, currentStatus);
    clearInterval(playbackInterval);
    playbackRequest?.abort();
    playbackRequest = null;
    fetchPlaybackState();
    playbackInterval = setInterval(fetchPlaybackState, 2000);
}

socket?.on('movie_changed', data => {
    const movie = data.movie;
    if (!movie?.id) return;
    movieId = movie.id;
    movieDuration = (data.duration_hours || movie.duration_hours || 0) * 3600 +
        (data.duration_minutes || movie.duration_minutes || 0) * 60;
    startTime = data.start_time;
    movieContentRating = movie.contentRating || null;
    movieVideoFormat = movie.videoFormat || null;
    movieAudioFormat = movie.audioFormat || null;
    movieDirectors = movie.directors || [];
    movieDescription = movie.description || null;
    movieTagline = movie.tagline || null;
    movieActors = movie.actors || [];
    showPlayback(data.resume_position || 0);
    document.title = movie.title ? 'Now Playing - ' + movie.title : 'Now Playing';
    posterImage.alt = (movie.title || 'Movie') + ' Poster';
    posterImage.src = movie.poster || '/static/images/no_poster.jpg';
});

socket?.on('set_default_poster', data => {
    clearMovieInfo();
    posterContainer.classList.remove('screensaver');
    posterContainer.classList.add('default-poster');
    isDefaultPoster = true;
    posterImage.alt = 'Default Poster';
    posterImage.src = data.poster || defaultPosterUrl;
    customTextContainer.style.display = 'flex';
    if (data.custom_text != null) customText.innerHTML = data.custom_text;
    scheduleMarquee();
});

socket?.on('settings_updated', data => {
    if (data.features?.poster_cinema_overlay !== undefined) {
        window.settings.features.poster_cinema_overlay = data.features.poster_cinema_overlay;
    }
    if (data.poster_mode) window.settings.features.poster_mode = data.poster_mode;
    if (data.timezone) configuredTimezone = data.timezone;
    if (data.custom_text != null) customText.innerHTML = data.custom_text;
    if (movieId) {
        // These are idle poster preferences. Keep active playback and its position.
        updateTimes(startTime, currentPlaybackPositionSeconds, currentStatus);
        return;
    }
    updateCinemaOverlays();
    if (isDefaultPoster) adjustCustomText();
});

socket?.on('update_screensaver', data => {
    if (!data?.poster) return;
    const currentSrc = posterImage.src;
    clearMovieInfo();
    posterContainer.classList.remove('default-poster');
    posterContainer.classList.add('screensaver');
    isDefaultPoster = false;
    customTextContainer.style.display = 'none';

    movieDirectors = data.directors || [];
    movieDescription = data.description || null;
    movieTagline = data.tagline || null;
    movieActors = data.actors || [];
    screensaverContentRating = data.contentRating || null;
    screensaverVideoFormat = data.videoFormat || null;
    screensaverAudioFormat = data.audioFormat || null;

    // Cancel both the fade and the pending image callbacks if a movie starts.
    posterImage.style.opacity = '0';
    posterTransition = setTimeout(() => {
        posterImage.onload = () => {
            cancelPosterTransition();
            updateCinemaOverlays();
        };
        posterImage.onerror = () => {
            cancelPosterTransition();
            posterImage.src = currentSrc;
        };
        posterImage.alt = 'Movie screensaver';
        posterImage.src = data.poster;
    }, 500);
});

function fetchTimezoneConfig() {
    fetch('/poster_settings', {cache: 'no-store'})
        .then(response => response.json())
        .then(data => {
            configuredTimezone = data.timezone;
            if (movieId) updateTimes(startTime, currentPlaybackPositionSeconds, currentStatus);
        })
        .catch(() => { /* Keep the browser clock if the server is unreachable. */ });
}

function getDisplayTagline() {
    return movieTagline || '';
}

function updateCinemaOverlays() {
    if (!cinemaOverlayTop || !cinemaOverlayBottom) return;

    var overlayEnabled = window.settings?.features?.poster_cinema_overlay !== false;
    var isInScreensaver = posterContainer.classList.contains('screensaver');
    var displayTagline = getDisplayTagline();
    var hasData = (movieDirectors && movieDirectors.length > 0) || displayTagline;
    var shouldShow = overlayEnabled && isInScreensaver && hasData;

    if (shouldShow) {
        posterContainer.classList.add('cinema-info');

        if (movieDirectors && movieDirectors.length > 0) {
            const roleEl = document.createElement('span');
            roleEl.className = 'director-role';
            roleEl.textContent = 'A film by';
            const nameEl = document.createElement('span');
            nameEl.className = 'director-name';
            nameEl.textContent = movieDirectors[0];
            directorText.innerHTML = '';
            directorText.appendChild(roleEl);
            directorText.appendChild(nameEl);
        } else {
            directorText.textContent = '';
        }

        taglineText.textContent = displayTagline;

        var hasCast = movieActors && movieActors.length > 0;
        if (hasCast && cinemaCast) {
            cinemaCast.textContent = movieActors.slice(0, 3).join('  \u2022  ').toUpperCase();
            cinemaOverlayBottom.classList.add('has-cast');
        } else if (cinemaCast) {
            cinemaCast.textContent = '';
            cinemaOverlayBottom.classList.remove('has-cast');
        }

        if (cinemaTechInfo) {
            var techParts = [];
            var vf = screensaverVideoFormat || movieVideoFormat;
            var af = screensaverAudioFormat || movieAudioFormat;
            var cr = screensaverContentRating || movieContentRating;
            if (vf) techParts.push(vf);
            if (af) techParts.push(af);
            if (cr) techParts.push(cr);
            cinemaTechInfo.textContent = techParts.length > 0 ? techParts.join('  \u2022  ') : '';
        }
    } else {
        posterContainer.classList.remove('cinema-info');
        cinemaOverlayBottom.classList.remove('has-cast');
        directorText.textContent = '';
        taglineText.textContent = '';
        if (cinemaCast) cinemaCast.textContent = '';
        if (cinemaTechInfo) cinemaTechInfo.textContent = '';
    }
}

// The marquee belongs on the screen inside the default artwork. The
// letterbox, safe area and fold can all move the image within the viewport.
function adjustCustomText() {
    if (!isDefaultPoster || !posterContainer.classList.contains('default-poster')) return;
    const frame = posterImage.getBoundingClientRect();
    if (!frame.width || !frame.height || !posterImage.naturalWidth) return;
    const scale = Math.min(frame.width / posterImage.naturalWidth, frame.height / posterImage.naturalHeight);
    const width = posterImage.naturalWidth * scale;
    const height = posterImage.naturalHeight * scale;
    Object.assign(customTextContainer.style, {
        left: ((frame.width - width) / 2 + width * .3062) + 'px',
        top: ((frame.height - height) / 2 + height * .24475) + 'px',
        width: width * .3896 + 'px',
        height: height * .1704 + 'px',
    });

    const textHeight = customTextContainer.clientHeight - posterLogo.offsetHeight;
    let low = 1;
    let high = 100;
    while (low < high) {
        const size = Math.ceil((low + high) / 2);
        customText.style.fontSize = size + 'px';
        if (customText.scrollWidth <= customTextContainer.clientWidth &&
            customText.scrollHeight <= textHeight) low = size;
        else high = size - 1;
    }
    customText.style.fontSize = low + 'px';
}

function clearMovieInfo() {
    cancelPosterTransition();
    clearInterval(playbackInterval);
    playbackRequest?.abort();
    playbackRequest = null;
    document.title = 'Now Playing';
    movieId = null;
    movieDuration = 0;
    startTime = null;
    currentStatus = 'UNKNOWN';
    movieDirectors = [];
    movieDescription = null;
    movieTagline = null;
    movieActors = [];
    movieContentRating = movieVideoFormat = movieAudioFormat = null;
    screensaverContentRating = screensaverVideoFormat = screensaverAudioFormat = null;
    clearInterval(infoRotationInterval);
    clearTimeout(infoTransition);
    infoItems.length = 0;
    rotatingInfoItemElement.replaceChildren();
    startTimeElement.textContent = '--:--';
    endTimeElement.textContent = '--:--';
    updateProgress(0);
    posterContainer.classList.remove('cinema-info');
    cinemaOverlayBottom.classList.remove('has-cast');
}

function updateProgress(position) {
    // All three servers report absolute seconds, including resumed sessions.
    currentPlaybackPositionSeconds = Math.max(0, Number(position) || 0);
    const percent = movieDuration > 0 ? Math.min(100, currentPlaybackPositionSeconds / movieDuration * 100) : 0;
    progressBar.style.width = percent + '%';
    progressBar.setAttribute('aria-valuenow', String(Math.round(percent)));
    // The readout changes less often than the playback position.
    const label = movieDuration > 0 ? Math.round(percent) + '% played' : 'Poster';
    const detail = movieDuration > 0
        ? formatRemainingTime(movieDuration - currentPlaybackPositionSeconds) + ' left'
        : movieId ? 'Now playing' : 'Standby';
    if (progressBar.dataset.screenLabel !== label) progressBar.dataset.screenLabel = label;
    if (progressBar.dataset.screenDetail !== detail) progressBar.dataset.screenDetail = detail;
}

function formatDateToTime(isoString) {
    if (!isoString) return '--:--';
    try {
        return new Date(isoString).toLocaleTimeString('en-US', {
            hour: 'numeric', minute: '2-digit', hour12: true, timeZone: configuredTimezone
        }).replace(/\s*(AM|PM)/, ' $1');
    } catch {
        return '--:--';
    }
}

function updateTimes(start, position, status) {
    const stopped = status === 'STOPPED';
    startTimeElement.textContent = stopped ? '--:--' : formatDateToTime(start);
    const remaining = Math.max(0, movieDuration - position);
    endTimeElement.textContent = stopped || !movieDuration ? '--:--' : formatDateToTime(Date.now() + remaining * 1000);
}

function updatePlaybackStatus(status) {
    playbackStatusElement.classList.remove('paused', 'ending', 'stopped');

    switch(status.toLowerCase()) {
        case 'playing':
            playbackStatusElement.textContent = "NOW PLAYING";
            playbackStatusElement.classList.remove('paused', 'ending', 'stopped');
            currentStatus = 'PLAYING';
            break;
        case 'paused':
            playbackStatusElement.textContent = "PAUSED";
            playbackStatusElement.classList.add('paused');
            playbackStatusElement.classList.remove('ending', 'stopped');
            currentStatus = 'PAUSED';
            break;
        case 'ending':
            playbackStatusElement.textContent = "ENDING";
            playbackStatusElement.classList.add('ending');
            playbackStatusElement.classList.remove('paused', 'stopped');
            currentStatus = 'ENDING';
            break;
        case 'stopped':
            playbackStatusElement.textContent = "STOPPED";
            playbackStatusElement.classList.add('stopped');
            playbackStatusElement.classList.remove('paused', 'ending');
            currentStatus = 'STOPPED';
            break;
        default:
            playbackStatusElement.textContent = status.toUpperCase();
            playbackStatusElement.classList.remove('paused', 'ending', 'stopped');
            currentStatus = 'UNKNOWN';
    }

    if (currentStatus === 'STOPPED' && !startTime) {
        startTimeElement.textContent = '--:--';
        endTimeElement.textContent = '--:--';
    }
}

async function fetchPlaybackState() {
    if (!movieId || playbackRequest || document.hidden) return;
    const request = new AbortController();
    playbackRequest = request;
    const timeout = setTimeout(() => request.abort(), 9000);
    try {
        const response = await fetch('/playback_state/' + encodeURIComponent(movieId), {
            cache: 'no-store', signal: request.signal
        });
        if (response.status === 404) {
            checkCurrentPoster();
            return;
        }
        if (!response.ok || response.redirected) return;
        const data = await response.json();
        if (request.signal.aborted || data.error || !data.status) return;

        updatePlaybackStatus(data.status);
        if (!startTime && data.start_time) startTime = data.start_time;
        if (Number(data.duration) > 0) movieDuration = Number(data.duration);
        if (data.position != null) {
            updateProgress(data.position);
            updateTimes(startTime, currentPlaybackPositionSeconds, currentStatus);
            if (infoItems[currentInfoIndex]?.label === 'Time Left') renderInfoItem();
        }
    } catch {
        // The next poll will retry. Do not clear the bar on an interrupted request.
    } finally {
        clearTimeout(timeout);
        if (playbackRequest === request) playbackRequest = null;
    }
}

let marqueeFrame;
function scheduleMarquee() {
    if (!isDefaultPoster || marqueeFrame) return;
    marqueeFrame = requestAnimationFrame(() => {
        marqueeFrame = null;
        adjustCustomText();
    });
}

function initialize() {
    fetchTimezoneConfig();
    if (movieId) {
        showPlayback(initialPosition);
    } else if (window.settings.features.poster_mode === 'screensaver') {
        isDefaultPoster = false;
        updateCinemaOverlays();
    } else {
        scheduleMarquee();
    }
}

function renderInfoItem() {
    const item = infoItems[currentInfoIndex];
    if (!item) return;
    const label = document.createElement('span');
    label.className = 'info-label';
    label.textContent = item.label;
    const value = document.createElement('span');
    value.className = 'info-value';
    value.textContent = item.valueGetter ? item.valueGetter() : item.value;
    rotatingInfoItemElement.replaceChildren(label, value);
}

function setupInfoRotation() {
    if (!rotatingInfoItemElement) return;

    clearInterval(infoRotationInterval);
    clearTimeout(infoTransition);
    infoItems.length = 0;

    if (movieContentRating) {
        infoItems.push({ label: 'Rating', value: movieContentRating });
    }
    if (movieVideoFormat) {
        infoItems.push({ label: 'Video', value: movieVideoFormat });
    }
    if (movieAudioFormat) {
        infoItems.push({ label: 'Audio', value: movieAudioFormat });
    }
    if (movieId && movieDuration > 0) {
        infoItems.push({
            label: 'Time Left',
            valueGetter: () => formatRemainingTime(movieDuration - currentPlaybackPositionSeconds)
        });
    }

    if (infoItems.length === 0) {
        rotatingInfoItemElement.innerHTML = '';
        return;
    }

    currentInfoIndex = 0;
    rotatingInfoItemElement.style.opacity = '1';
    renderInfoItem();
    if (infoItems.length > 1) {
        infoRotationInterval = setInterval(() => {
            rotatingInfoItemElement.style.opacity = '0';
            infoTransition = setTimeout(() => {
                currentInfoIndex = (currentInfoIndex + 1) % infoItems.length;
                renderInfoItem();
                rotatingInfoItemElement.style.opacity = '1';
            }, 500);
        }, 10000);
    }
}

function formatRemainingTime(totalSeconds) {
    if (totalSeconds < 0) totalSeconds = 0;

    if (totalSeconds === 0) {
        return "0m";
    }

    const hours = Math.floor(totalSeconds / 3600);
    const minutes = Math.floor((totalSeconds % 3600) / 60);

    let parts = [];
    if (hours > 0) {
        parts.push(`${hours}h`);
        parts.push(`${minutes}m`);
    } else {
        if (minutes > 0) {
            parts.push(`${minutes}m`);
        } else {
            parts.push("1m");
        }
    }
    return parts.join(' ');
}

// Observe the artwork itself. Its size can change on fold or a safe-area
// update without a separate orientationchange event.
if (typeof ResizeObserver !== 'undefined') {
    const observer = new ResizeObserver(scheduleMarquee);
    observer.observe(posterImage);
    observer.observe(posterContainer);
}
posterImage.addEventListener('load', scheduleMarquee);
document.fonts.ready.then(scheduleMarquee);
window.addEventListener('DOMContentLoaded', initialize);
window.addEventListener('resize', scheduleMarquee);
document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    scheduleMarquee();
    checkCurrentPoster();
    fetchPlaybackState();
});
