import {button, el, icon, link, notify, panel} from './library.js';

const picture = {name: 'now-watching.png', type: 'image/png'};

function tile(control, label, glyph, style) {
    control.className = 'share-tile';
    control.append(icon(glyph, style), el('span', '', label));
    return control;
}

function tileRow(tiles) {
    const row = el('div', 'share-row');
    row.append(...tiles);
    return row;
}

function appLinks(text) {
    const message = encodeURIComponent(text);
    const [headline] = text.split('\n');
    const address = text.match(/https:\S+/)?.[0];
    const apps = [['WhatsApp', 'https://wa.me/?text=' + message, 'whatsapp', 'brands']];
    if (address) {
        apps.push(['Telegram', 'https://t.me/share/url?url=' + encodeURIComponent(address) +
            '&text=' + encodeURIComponent(headline), 'telegram', 'brands']);
    }
    if (/Mac|iPhone|iPad|Android/.test(navigator.userAgent)) {
        apps.push(['Messages', 'sms:?&body=' + message, 'comment', 'solid']);
    }
    apps.push(['Email', 'mailto:?subject=' + encodeURIComponent(headline) + '&body=' + message, 'envelope', 'solid']);

    return apps.map(([name, url, glyph, style]) => {
        const app = link('', url);
        // A blank tab would stay behind after the mail or message app opens.
        if (!url.startsWith('https:')) app.removeAttribute('target');
        return tile(app, name, glyph, style);
    });
}

async function copyText(text, dialog) {
    if (navigator.clipboard) return navigator.clipboard.writeText(text);
    // Pages on plain HTTP have no clipboard API. The field has to be inside
    // the dialog, because everything behind a modal dialog is inert.
    const focused = document.activeElement;
    const field = el('textarea', 'sr-only');
    field.value = text;
    field.readOnly = true;
    dialog.append(field);
    field.select();
    const copied = document.execCommand('copy');
    field.remove();
    focused?.focus();
    if (!copied) throw new Error('Copy failed');
}

function copyAction(label, glyph, copy) {
    return tile(button('', '', async () => {
        try {
            await copy();
            notify('Copied');
        } catch {
            notify('Your browser did not allow copying.', true);
        }
    }), label, glyph);
}

export async function shareNowWatching(data) {
    const {build, describe} = window.nowWatchingShare;
    const text = describe(data);
    const {dialog, content, signal} = panel('Share', 'share-panel');
    const sendsFiles = Boolean(navigator.canShare?.({files: [new File([''], picture.name, picture)]}));
    let file;

    const preview = el('div', 'share-preview');
    preview.setAttribute('aria-busy', 'true');
    preview.append(icon('spinner'));

    const send = button('Share', 'action primary', async () => {
        try {
            await navigator.share({files: [file], text});
            dialog.close();
        } catch (error) {
            if (error.name !== 'AbortError') notify('The share menu did not open. Copy or save the picture instead.', true);
        }
    }, 'arrow-up-from-bracket');
    const copy = copyAction('Copy picture', 'image', () =>
        navigator.clipboard.write([new ClipboardItem({[picture.type]: file})]));
    const save = tile(el('a'), 'Save picture', 'download');
    save.download = picture.name;
    const pictureTiles = navigator.clipboard?.write && window.ClipboardItem ? [copy, save] : [save];
    for (const item of pictureTiles) item.hidden = true;
    send.disabled = true;

    const options = el('div', 'share-options');
    const hint = el('p', 'share-hint');
    const actions = tileRow([...pictureTiles, copyAction('Copy text', 'copy', () => copyText(text, dialog))]);
    if (sendsFiles) {
        options.append(send, actions);
    } else {
        const gesture = matchMedia('(hover: hover)').matches ? 'right-click it' : 'press and hold it';
        hint.textContent = pictureTiles.includes(copy) ? 'To send the picture itself, copy it and paste it into your chat.' :
            'To send the picture itself, ' + gesture + ' and choose Copy or Share.';
        options.append(el('h3', '', 'Send the movie details'), tileRow(appLinks(text)),
            el('h3', '', 'Copy or save'), actions, hint);
    }
    content.append(preview, options);

    try {
        const canvas = await build(data);
        const blob = await new Promise(resolve => canvas.toBlob(resolve, picture.type));
        if (signal.aborted) return;
        if (!blob) throw new Error('No picture');
        file = new File([blob], picture.name, picture);
        const url = URL.createObjectURL(file);
        signal.addEventListener('abort', () => URL.revokeObjectURL(url));
        const image = el('img');
        image.alt = text.split('\n')[0];
        image.src = save.href = url;
        preview.replaceChildren(image);
        for (const item of pictureTiles) item.hidden = false;
        send.disabled = false;
        if (sendsFiles) send.focus();
    } catch {
        if (signal.aborted) return;
        preview.replaceChildren(icon('image'), el('p', 'muted', 'The picture could not be created.'));
        send.hidden = true;
        hint.remove();
    }
    preview.removeAttribute('aria-busy');
}
