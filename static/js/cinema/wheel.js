// A pick lands on a wheel of posters while its page loads underneath.
import {$, calm, el, flags, thumbnail} from './library.js';

const SLOTS = 18;
const STEP = 360 / SLOTS;
let stop = () => {};
let audio, sample, rest;

/** Browsers allow sound only from a click or key press, so wake it before the movie loads. */
export function readyWheel() {
    if (!flags.wheel || !flags.wheelSound || calm.matches) return;
    audio ??= new AudioContext();
    sample ??= drawTick();
    audio.resume().catch(() => {});
    // Let the speaker rest between picks.
    clearTimeout(rest);
    rest = setTimeout(() => audio.suspend(), 15000);
}

// A short wooden click: two fading tones and a touch of noise.
function drawTick() {
    const rate = audio.sampleRate;
    const buffer = audio.createBuffer(1, Math.ceil(rate * .05), rate);
    const wave = buffer.getChannelData(0);
    for (let i = 0; i < wave.length; i++) {
        const t = i / rate;
        const tone = (pitch, fade) => Math.sin(2 * Math.PI * pitch * t) * Math.exp(-t * fade);
        wave[i] = tone(1500, 140) + .5 * tone(630, 90) + .25 * (Math.random() * 2 - 1) * Math.exp(-t * 260);
    }
    return buffer;
}

/** Tick as each poster reaches the pointer, last the pick. The audio clock keeps slow screens from dropping one. */
async function playTicks(spin, posters, signal) {
    await audio.resume();
    if (signal.aborted) return;
    const output = new GainNode(audio);
    output.connect(audio.destination);
    signal.addEventListener('abort', () => output.disconnect());
    const {duration, easing} = spin.effect.getTiming();
    const ahead = new Animation(new KeyframeEffect(null, null, {duration, easing}));
    const now = spin.currentTime;
    const start = audio.currentTime - now / 1000;
    // Slightly higher and louder as the wheel slows down.
    const tick = (time, progress) => {
        const source = new AudioBufferSourceNode(audio, {buffer: sample, playbackRate: 1 + .25 * progress});
        source.connect(new GainNode(audio, {gain: .2 + .2 * progress})).connect(output);
        source.start(start + time / 1000);
    };
    let passed;
    for (let time = now; time < duration; time += 2) {
        ahead.currentTime = time;
        const {progress} = ahead.effect.getComputedTiming();
        const reached = Math.floor(progress * posters);
        if (reached > passed) tick(time, progress);
        passed = reached;
    }
    tick(duration, 1);
}

const turned = slots => ({transform: `translateZ(calc(var(--radius) * -1)) rotateY(${slots * STEP}deg)`});

function buildWheel(movies) {
    const wheel = el('div', 'wheel');
    const scene = el('div', 'wheel-scene');
    const stage = el('div', 'wheel-stage');
    const ring = el('div', 'wheel-ring');
    const pointer = el('span', 'wheel-pointer');
    wheel.setAttribute('aria-hidden', 'true');
    for (let slot = 0; slot < SLOTS; slot++) {
        const card = thumbnail(movies[slot % movies.length], 'poster-art wheel-card');
        card.style.setProperty('--turn', slot * STEP + 'deg');
        for (const image of card.querySelectorAll('img')) image.loading = 'eager';
        ring.append(card);
    }
    stage.append(ring, pointer);
    scene.append(stage);
    wheel.append(scene);
    return {wheel, scene, ring, pointer};
}

/** Carry the winning poster from the wheel to its place on the movie page. */
function deliver(wheel, scene, winner) {
    const cover = $('#cover');
    const from = winner.getBoundingClientRect();
    const to = cover.getBoundingClientRect();
    const poster = ($('#poster_img').hidden ? winner : cover).cloneNode(true);
    for (const node of [poster, ...poster.querySelectorAll('[id]')]) node.removeAttribute('id');
    poster.className = 'movie-poster wheel-winner';
    for (const side of ['left', 'top', 'width', 'height']) poster.style[side] = to[side] + 'px';
    winner.style.visibility = 'hidden';
    wheel.append(poster);
    scene.animate({opacity: [1, 0]}, {duration: 300, fill: 'forwards'});
    return poster.animate({
        transform: [`translate(${from.left - to.left}px, ${from.top - to.top}px) scale(${from.width / to.width})`, 'none'],
    }, {duration: 450, easing: 'cubic-bezier(.4, 0, .15, 1)'}).finished;
}

/** Spin to a movie that was drawn already. Repeated shuffles get a shorter turn. */
export async function spinWheel({movie, suggestions}, again) {
    stop();
    const movies = [movie, ...suggestions];
    if (!flags.wheel || calm.matches || document.hidden || movies.length < 3) return;
    const {wheel, scene, ring, pointer} = buildWheel(movies);
    const ending = new AbortController();
    const {signal} = ending;
    stop = () => {
        if (signal.aborted) return;
        ending.abort();
        wheel.style.pointerEvents = 'none';
        wheel.animate({opacity: [1, 0]}, {duration: 160}).onfinish = () => wheel.remove();
    };
    wheel.addEventListener('click', stop, {signal});
    document.addEventListener('visibilitychange', stop, {signal});
    document.addEventListener('keydown', event => {
        if (event.repeat) return;
        // These keys would also press the Shuffle button that still has focus.
        if (['Enter', ' ', 'Escape'].includes(event.key)) event.preventDefault();
        stop();
    }, {signal, capture: true});
    document.body.append(wheel);

    const passing = again ? 13 : 22;
    const spin = ring.animate([turned(passing), turned(0)], {
        duration: again ? 1500 : 2500, easing: 'cubic-bezier(.2, .45, .6, .96)', fill: 'both',
    });
    // Without permission to play sound, the wheel just turns silently.
    if (audio) playTicks(spin, passing, signal).catch(() => {});
    function flick() {
        if (signal.aborted || spin.playState === 'finished') return;
        // Every poster pushes the pointer aside, then it springs back.
        const beyond = spin.effect.getComputedTiming().progress * passing % 1;
        pointer.style.transform = `rotate(${-26 * Math.max(0, 1 - 2 * beyond) ** 2}deg)`;
        requestAnimationFrame(flick);
    }
    flick();
    await spin.finished;
    if (signal.aborted) return;
    pointer.style.transform = '';
    pointer.animate({transform: ['rotate(-26deg)', 'none']}, {duration: 220, easing: 'ease-out'});
    ring.firstChild.classList.add('landed');
    await new Promise(resolve => setTimeout(resolve, again ? 120 : 220));
    if (signal.aborted) return;
    await deliver(wheel, scene, ring.firstChild);
    if (signal.aborted) return;
    ending.abort();
    wheel.remove();
}
