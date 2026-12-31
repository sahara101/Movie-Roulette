// Release notes are Markdown from GitHub. Building elements keeps any HTML in them as plain text.
const INLINE = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>]*[^\s<>).,;:])/g;

function inline(text) {
    const parts = document.createDocumentFragment();
    let from = 0;
    for (const match of text.matchAll(INLINE)) {
        const [whole, bold, code, label, target, address] = match;
        const node = document.createElement(bold ? 'strong' : code ? 'code' : 'a');
        if (bold) node.append(inline(bold));
        else node.textContent = code || label || address;
        if (node.matches('a')) Object.assign(node, {href: target || address, target: '_blank', rel: 'noopener noreferrer'});
        parts.append(text.slice(from, match.index), node);
        from = match.index + whole.length;
    }
    parts.append(text.slice(from));
    return parts;
}

export function releaseNotes(text) {
    const notes = document.createElement('div');
    notes.className = 'release-notes';
    const add = (parent, tag) => parent.appendChild(document.createElement(tag));
    let lists = [];
    for (const line of text.split(/\r?\n/)) {
        const [, indent, item] = line.match(/^(\s*)[-*+] +(.+)/) || [];
        if (item) {
            while (lists.length && indent.length < lists.at(-1).indent) lists.pop();
            if (!lists.length || indent.length > lists.at(-1).indent) {
                lists.push({indent: indent.length, list: add(lists.at(-1)?.list.lastElementChild || notes, 'ul')});
            }
            add(lists.at(-1).list, 'li').append(inline(item));
            continue;
        }
        const copy = line.trim();
        if (!copy || /^([-*_])\1{2,}$/.test(copy)) continue;
        lists = [];
        const heading = copy.match(/^(#{1,6}) +(.+)/);
        add(notes, heading ? (heading[1].length < 3 ? 'h3' : 'h4') : 'p').append(inline(heading ? heading[2] : copy));
    }
    return notes;
}
