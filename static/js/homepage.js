// Homepage embeds the Modern movie card without loading the interactive app.
import {peopleFor} from './cinema/credits.js';

const byId = id => document.getElementById(id);
const message = byId('messageContainer');

function showCredits(movie) {
    for (const [type, label] of [['director', 'Directing'], ['writer', 'Writing'], ['actor', 'Cast']]) {
        const names = peopleFor(movie, type).slice(0, 3).map(person => person.name);
        byId(type + 's').textContent = names.length ? label + ' · ' + names.join(', ') : '';
    }
}

function showMovie(movie) {
    byId('title').textContent = movie.title;
    const hours = Number(movie.duration_hours) || 0;
    const minutes = Number(movie.duration_minutes) || 0;
    const runtime = [hours && hours + 'h', minutes && minutes + 'm'].filter(Boolean).join(' ');
    byId('year_duration').textContent = [movie.year, runtime, movie.contentRating].filter(Boolean).join(' · ');
    const genres = Array.isArray(movie.genres) ? movie.genres : [movie.genres];
    byId('genres').textContent = genres.map(genre => genre?.name || genre).filter(Boolean).join(' · ');
    byId('description').textContent = movie.description || movie.overview || '';
    showCredits(movie);

    const poster = byId('poster_img');
    const fallback = '/static/images/no_poster.jpg';
    poster.addEventListener('error', () => { poster.src = fallback; }, {once: true});
    poster.src = movie.poster || fallback;
    if (movie.background) {
        byId('img_background').style.backgroundImage = 'url(' + JSON.stringify(movie.background) + ')';
    }
    message.classList.add('hidden');
    byId('movieContent').classList.remove('hidden');
    document.body.classList.add('has-movie');

    // Missing credits are optional. Never delay the local poster or synopsis.
    if (!movie.credits && /^\d+$/.test(movie.tmdb_id)) {
        fetch('/api/library/movie/' + movie.tmdb_id)
            .then(response => response.ok ? response.json() : null)
            .then(details => {
                if (details?.credits) showCredits({...movie, credits: details.credits});
            }).catch(() => {});
    }
}

async function loadMovie(delay = 2000) {
    try {
        const response = await fetch('/random_movie?watch_status=unwatched', {cache: 'no-store'});
        if (response.status === 202) {
            message.textContent = 'Preparing your movie library…';
        } else if (response.status === 404) {
            message.textContent = 'No unwatched movies available.';
            return;
        } else if (response.redirected || [401, 403].includes(response.status)) {
            message.textContent = 'Sign in to Movie Roulette to see a movie here.';
            return;
        } else {
            if (!response.ok) throw new Error('Library unavailable');
            const {movie} = await response.json();
            if (!movie?.title) throw new Error('No movie returned');
            showMovie(movie);
            return;
        }
    } catch {
        message.textContent = 'Waiting for your movie library…';
    }
    setTimeout(() => loadMovie(Math.min(30000, delay * 2)), delay);
}

loadMovie();
