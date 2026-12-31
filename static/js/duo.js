// Screen geometry is local to this window. A fold, rotation, or keyboard
// resize must never reload a movie or replace the active dialog.
(() => {
    'use strict';
    const root = document.documentElement;
    const grids = document.querySelectorAll('body.cinema :is(#collectionGrid, #collection-grid, #requestGrid, #recentGrid)');
    const viewport = window.visualViewport;
    const app = matchMedia('(display-mode: standalone), (display-mode: minimal-ui)');
    const touch = matchMedia('(pointer: coarse) and (hover: none)');
    const book = matchMedia('(horizontal-viewport-segments: 2)');
    const table = matchMedia('(vertical-viewport-segments: 2)');
    const folded = matchMedia('(device-posture: folded)');
    const picker = document.getElementById('displayLayout');
    const navigation = document.querySelector('.mr-top .mr-links');
    const sideFind = document.getElementById('sideFind');
    const more = document.getElementById('moreActions');
    const extra = document.getElementById('extraActions');
    const goBack = document.querySelector('#previousPick, .grid-back');
    const gridBack = goBack?.matches('.grid-back');
    const backHome = goBack?.parentElement;
    const backSibling = goBack?.nextElementSibling;
    const backStyle = goBack?.className;
    const sideKey = 'movie_roulette_side_navigation';
    const statusSource = document.querySelector('[data-screen-label]');
    const posterLinks = document.querySelectorAll('a[href="/poster"][target="_blank"]');
    const posterReturn = document.getElementById('posterReturn');
    const storageKey = 'movie_roulette_screen_layout';
    const posture = navigator.devicePosture;
    let choice = preference();
    let sideEnabled = sidePreference();
    let frame;
    let lastLayout;
    let lastFlow;
    let readingPosition;
    let restoredScroll;
    let statusRow;

    // Safari treats focus moved by a script as keyboard focus. Record the real
    // input method so the focus ring appears only for keyboard navigation.
    root.toggleAttribute('data-pointer', true);
    document.addEventListener('pointerdown', () => root.toggleAttribute('data-pointer', true), true);
    document.addEventListener('keydown', event => {
        if (event.key === 'Tab' || event.key?.startsWith('Arrow')) root.removeAttribute('data-pointer');
    }, true);

    function preference() {
        try {
            const value = localStorage.getItem(storageKey);
            if (value === 'flat' || value === 'split') return value;
        } catch { /* A private browsing window can still change its own layout. */ }
        return 'auto';
    }

    function pixels(name, value) {
        const text = value + 'px';
        if (root.style.getPropertyValue(name) !== text) root.style.setProperty(name, text);
    }

    function sidePreference() {
        try { return localStorage.getItem(sideKey) !== 'off'; }
        catch { return true; }
    }

    // Keep the installed app's navigation preference local to this display.
    if (navigation) {
        window.cinemaNavigation = {
            get enabled() { return sideEnabled; },
            set enabled(value) {
                sideEnabled = value;
                try { localStorage.setItem(sideKey, value ? 'on' : 'off'); } catch { /* session only */ }
                update();
            },
        };
    }

    // The cover can expose a wide system inset or only the narrower app
    // viewport. Never put a button in the area occupied by the camera/clock.
    function sideNavigation(width, height, layout, hinge, inset) {
        if ((!navigation && !posterReturn) || !sideEnabled || !layout || (extra && !extra.showPopover)) return;
        const left = inset('left'), right = inset('right');
        const edge = Math.max(left, right);
        // With the system strip outside the viewport the closed display
        // can be 382px wide and retain its full height in standalone mode.
        const ratio = width / height;
        const compact = width >= 380 && ratio < .80 && (ratio >= .60 || (!inset('top') && height <= 680));
        const cover = layout === 'cover' && width < height && (edge >= 64 || compact);
        const open = width >= 720 && width > height && height >= 510 && hinge?.axis !== 'tabletop';
        if (!cover && !open) return;

        const vertical = edge >= 64;
        const side = vertical && left > right ? 'left' : 'right';
        const room = vertical ? edge : right + (cover ? 68 : 78);
        const top = vertical ? Math.max(inset('top') + 12, 174) : inset('top') + 12;
        const available = height - top - Math.max(16, inset('bottom'));
        const content = width - room - (side === 'left' ? right : left);
        if (available < (cover ? 398 : 452) || content < 310) return;
        if (hinge && (side === 'left' ? hinge.start : width - hinge.end) - room < 286) return;
        // Keep the five destinations and search in the same place across
        // pages. Reserve room for Previous if all targets can stay >= 44px.
        const slots = cover ? 8 : 9;
        const canStep = available >= (slots + 1) * 44 + 44;
        const step = Math.min(52, Math.floor((available - 44) / (slots + Number(canStep))));
        return {side, room, top, step, canStep, center: vertical ? edge / 2 + 3 : (room + right) / 2};
    }

    // Keep each control in its own modal's focus order, but paint it outside
    // the scrolling panel. Fixed descendants alone can be clipped by WebKit.
    const dialogActions = '.panel-head > .icon-btn, .series-pager, #collection_modal_close, ' +
        '.credit-head .text-btn, #settingsSearch .finder-bar > button';
    const watchActions = new MutationObserver(syncDialogActions);
    function syncDialogActions() {
        watchActions.disconnect();
        const side = root.hasAttribute('data-side-nav');
        const dialogs = side ? 'dialog[open], dialog[data-rail-actions]' : 'dialog[data-rail-actions]';
        for (const dialog of document.querySelectorAll(dialogs)) {
            const controls = dialog.querySelectorAll(dialogActions);
            let enabled = side && dialog.open && controls.length > 0;
            if (enabled) {
                try {
                    for (const control of controls) {
                        if (control.closest('[hidden]')) {
                            control.removeAttribute('popover');
                        } else if (!control.matches(':popover-open')) {
                            control.popover = 'manual';
                            control.showPopover();
                            // A canceled beforetoggle can leave showPopover() without an error.
                            if (!control.matches(':popover-open')) {
                                enabled = false;
                                break;
                            }
                        }
                    }
                } catch {
                    // Keep the normal inline header if the top layer is unavailable.
                    enabled = false;
                }
            }
            if (!enabled) {
                for (const control of controls) control.removeAttribute('popover');
            }
            dialog.toggleAttribute('data-rail-actions', enabled);
            // The filmography adds its Back button after the profile loads.
            if (enabled) watchActions.observe(dialog, {
                subtree: true, childList: true, attributeFilter: ['hidden'],
            });
        }
    }

    new MutationObserver(syncDialogActions).observe(document.body, {
        subtree: true, attributeFilter: ['open'],
    });

    function placeNavigation(rail) {
        if (sideFind) sideFind.hidden = !rail;
        if (rail) {
            root.dataset.sideNav = rail.side;
            pixels('--side-center', rail.center);
            pixels('--side-top', rail.top);
            pixels('--side-room', rail.room);
            pixels('--side-step', rail.step);
        } else {
            delete root.dataset.sideNav;
            for (const name of ['--side-center', '--side-top', '--side-room', '--side-step']) {
                root.style.removeProperty(name);
            }
        }
        syncDialogActions();
        if (!extra) return;
        if (goBack && more) {
            const onRail = rail && (rail.canStep || gridBack);
            const parent = onRail ? more.parentElement : backHome;
            if (goBack.parentElement !== parent) {
                const focused = document.activeElement === goBack;
                goBack.className = onRail ? (gridBack ? 'mr-icon grid-back' : 'mr-icon') : backStyle;
                parent.insertBefore(goBack, onRail ? more : backSibling);
                if (focused) goBack.focus({preventScroll: true});
            }
        }
        // The very same controls stay wired to their shortcuts and dialogs.
        if (extra.hasAttribute('popover') !== !!rail) {
            if (rail) extra.setAttribute('popover', 'auto');
            else extra.removeAttribute('popover');
            more.hidden = !rail;
        }
    }

    sideFind?.addEventListener('click', () => {
        const field = document.getElementById(sideFind.dataset.target);
        if (field?.matches('button')) field.click();
        else if (field) {
            field.focus({preventScroll: true});
            field.scrollIntoView({block: 'center', behavior: 'instant'});
        }
    });

    extra?.addEventListener('click', event => {
        if (extra.hasAttribute('popover') && extra.matches(':popover-open') && event.target.closest('a,button:not(.user-menu-trigger)')) {
            extra.hidePopover();
        }
    }, true);
    extra?.addEventListener('toggle', event => {
        if (event.newState === 'closed') {
            extra.querySelector('.user-menu')?.classList.remove('active');
            extra.querySelector('.user-menu-trigger')?.setAttribute('aria-expanded', 'false');
        }
    });

    // The center of the translucent system inset is a secondary readout only.
    // Observe just the existing count or label, never the movie grid or a form.
    function showScreenStatus(visible) {
        if (!statusSource || Boolean(statusRow) === visible) return;
        if (!visible) {
            statusRow.observer.disconnect();
            statusRow.element.remove();
            statusRow = null;
            return;
        }
        const element = document.createElement('div');
        element.className = 'screen-status';
        element.setAttribute('aria-hidden', 'true');
        const title = document.createElement('span');
        const detail = document.createElement('span');
        const mirrorCount = statusSource.matches('#collectionCount, #gridCount');
        element.append(title, detail);
        function render() {
            title.textContent = statusSource.dataset.screenLabel;
            detail.textContent = mirrorCount ? statusSource.textContent : statusSource.dataset.screenDetail;
        }
        const observer = new MutationObserver(render);
        observer.observe(statusSource, {
            attributeFilter: ['data-screen-label', 'data-screen-detail'],
            childList: mirrorCount,
        });
        render();
        document.body.append(element);
        statusRow = {element, observer};
    }

    // The top visible row changes when a grid changes its column count or
    // moves from document scrolling to pane scrolling. Remember a real card
    // in the row, so switching screens does not jump back to the first film.
    function rememberCard(event) {
        if (!root.dataset.pwaLayout || root.clientWidth !== lastFlow?.width) return;
        const grid = [...grids].find(node => node.offsetHeight);
        if (!grid) return;
        const pane = grid.parentElement;
        const scrolling = root.dataset.duo ? pane : document;
        if (event.target !== scrolling) return;
        // A delayed scroll event can land after the new safe areas change
        // the column count. Keep the same movie through pixel rounding,
        // even when that event arrives several frames after scrollIntoView.
        const offset = scrolling === document ? window.scrollY : pane.scrollTop;
        if (readingPosition?.isConnected && restoredScroll?.target === scrolling &&
            Math.abs(offset - restoredScroll.offset) <= 1) return;
        restoredScroll = null;
        const top = root.dataset.duo ? pane.getBoundingClientRect().top :
            Math.max(0, document.querySelector('.mr-top, .main-nav').getBoundingClientRect().bottom);
        if (grid.getBoundingClientRect().top > top + 24) {
            readingPosition = null;
            return;
        }
        // A shelf can contain many pages. Locate the first visible row
        // without measuring every poster on a scroll event.
        const cards = grid.children;
        let low = 0, high = cards.length;
        while (low < high) {
            const mid = Math.floor((low + high) / 2);
            if (cards[mid].getBoundingClientRect().bottom < top + 44) low = mid + 1;
            else high = mid;
        }
        const first = cards[low];
        // The same movie can move into the middle of a wider row.
        if (first && readingPosition?.parentElement === grid && readingPosition.offsetTop === first.offsetTop) return;
        readingPosition = first;
    }

    function keepCardInView(width, usableWidth, layout, hinge) {
        const previous = lastFlow;
        const key = [width, usableWidth, layout, hinge?.axis, hinge?.start, hinge?.end].join('/');
        lastFlow = {width, key};
        if (!layout || !readingPosition?.isConnected || !readingPosition.offsetHeight ||
            previous?.key === key) return;
        readingPosition.scrollIntoView({block: 'start', behavior: 'instant'});
        const target = hinge ? readingPosition.parentElement.parentElement : document;
        restoredScroll = {target, offset: hinge ? target.scrollTop : window.scrollY};
    }

    function fold(width, height, style) {
        if (choice === 'flat') return;
        // Segments are reported in viewport coordinates. Their order can
        // change when the user turns the phone through 180 degrees.
        const segments = window.viewport?.segments || viewport?.segments;
        let axis;
        let start;
        let end;
        if (segments?.length === 2) {
            const [a, b] = segments;
            if (a.right <= b.left || b.right <= a.left) {
                axis = 'book';
                start = Math.min(a.right, b.right);
                end = Math.max(a.left, b.left);
            } else if (a.bottom <= b.top || b.bottom <= a.top) {
                axis = 'tabletop';
                start = Math.min(a.bottom, b.bottom);
                end = Math.max(a.top, b.top);
            }
        }
        if (!axis && (book.matches || table.matches)) {
            axis = book.matches ? 'book' : 'tabletop';
            start = parseFloat(style.getPropertyValue('--segment-first'));
            end = parseFloat(style.getPropertyValue('--segment-second'));
        }
        if (!axis && (choice === 'split' || posture?.type === 'folded' || folded.matches)) {
            axis = width >= height ? 'book' : 'tabletop';
        }
        if (!axis) return;
        const length = axis === 'book' ? width : height;
        if (!(start > 0) || !(end > 0)) start = end = length / 2;
        if (start < 305 || end < start || length - end < 305) return;
        return {axis, start: start - 20, end: end + 20};
    }

    function update() {
        frame = null;
        const width = root.clientWidth;
        const height = innerHeight;
        const style = getComputedStyle(root);
        const inset = edge => parseFloat(style.getPropertyValue('--safe-' + edge)) || 0;
        const usableWidth = width - inset('left') - inset('right');
        const usableHeight = height - inset('top') - inset('bottom');
        const standalone = app.matches || navigator.standalone === true;
        const segments = book.matches || table.matches ||
            window.viewport?.segments?.length === 2 || viewport?.segments?.length === 2;
        const handheld = (standalone || touch.matches || segments || folded.matches || posture?.type === 'folded') &&
            (width <= 1200 || segments) && !document.body.classList.contains('widget');
        const expandable = handheld && (segments ||
            (Math.min(width, height) >= 480 && Math.max(width, height) >= 720));
        const hinge = expandable ? fold(width, height, style) : null;
        const layout = !handheld ? '' : usableWidth < 500 ? 'cover'
            : usableHeight <= 515 && usableWidth > usableHeight ? 'short'
            : usableWidth < 780 ? 'open' : 'wide';
        const rail = standalone && sideNavigation(width, height, layout, hinge, inset);
        const contentWidth = rail ? width - rail.room - inset(rail.side === 'left' ? 'right' : 'left') : usableWidth;
        const visual = viewport && Math.abs(viewport.scale - 1) < .02 ? viewport : null;
        const obscured = Math.max(0, height - (visual?.height || height));
        const keyboard = obscured > 100 && document.activeElement?.matches('input, textarea, [contenteditable]');
        const state = [layout, expandable, hinge?.axis, hinge?.start, hinge?.end,
            width, height, usableWidth, usableHeight, rail?.side, rail?.top, rail?.room, rail?.step].join('/');
        const changed = lastLayout !== state;
        lastLayout = state;

        root.toggleAttribute('data-standalone', standalone);
        root.toggleAttribute('data-keyboard', !!keyboard);
        showScreenStatus(standalone && expandable && usableWidth >= 580 && inset('top') >= 18);
        pixels('--visual-height', visual?.height || height);
        pixels('--visual-top', visual?.offsetTop || 0);
        pixels('--keyboard-inset', keyboard ? obscured : 0);
        if (!changed) return;
        if (layout) root.dataset.pwaLayout = layout;
        else delete root.dataset.pwaLayout;
        root.toggleAttribute('data-narrow', contentWidth < 405);
        root.toggleAttribute('data-tight-book', hinge?.axis === 'book' &&
            hinge.start - (rail?.side === 'left' ? rail.room : inset('left')) < 390);
        placeNavigation(rail);
        if (picker) {
            picker.parentElement.hidden = !expandable;
            picker.value = choice;
        }
        if (hinge) {
            pixels('--duo-start', hinge.start);
            pixels('--duo-end', hinge.end);
            root.dataset.duo = hinge.axis;
        } else {
            delete root.dataset.duo;
            root.style.removeProperty('--duo-start');
            root.style.removeProperty('--duo-end');
        }
        if (grids.length) keepCardInView(width, contentWidth, layout, hinge);
        window.dispatchEvent(new Event('screen-layout'));
    }

    function schedule() {
        if (!frame) frame = requestAnimationFrame(update);
    }

    // Installed apps have no browser toolbar. Keep Poster in this window
    // and reveal the way back on demand, leaving the artwork unobstructed.
    if (app.matches || navigator.standalone === true) {
        for (const posterLink of posterLinks) {
            posterLink.removeAttribute('target');
            posterLink.removeAttribute('aria-label');
            posterLink.querySelector('.mr-external')?.remove();
        }
        if (posterReturn) {
            let hideTimer;
            posterReturn.hidden = false;
            function reveal() {
                clearTimeout(hideTimer);
                posterReturn.classList.add('visible');
                hideTimer = setTimeout(() => posterReturn.classList.remove('visible'), 3500);
            }
            document.addEventListener('pointerdown', reveal);
            document.addEventListener('keydown', reveal);
            posterReturn.addEventListener('click', event => {
                if (history.length > 1 && document.referrer.startsWith(location.origin + '/')) {
                    event.preventDefault();
                    history.back();
                }
            });
        }
    }

    picker?.addEventListener('change', () => {
        choice = picker.value;
        try { localStorage.setItem(storageKey, choice); } catch { /* tab only */ }
        update();
    });
    window.addEventListener('storage', event => {
        if (event.key && event.key !== storageKey && event.key !== sideKey) return;
        choice = preference();
        sideEnabled = sidePreference();
        lastLayout = null;
        schedule();
    });
    window.addEventListener('pageshow', () => {
        choice = preference();
        sideEnabled = sidePreference();
        lastLayout = null;
        schedule();
    });
    for (const media of [app, touch, book, table, folded, posture, screen.orientation]) {
        media?.addEventListener?.('change', schedule);
    }
    window.addEventListener('resize', schedule);
    if (grids.length) document.addEventListener('scroll', rememberCard, {passive: true, capture: true});
    viewport?.addEventListener('resize', schedule);
    viewport?.addEventListener('scroll', schedule);
    document.addEventListener('focusin', schedule);
    document.addEventListener('focusout', schedule);
    update();

    if ('serviceWorker' in navigator && window.top === window && !root.hasAttribute('data-offline')) {
        navigator.serviceWorker.register('/service-worker.js').catch(() => {});
    }
})();
