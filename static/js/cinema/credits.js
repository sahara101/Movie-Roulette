// Credit ordering and deduplication are shared by Cinema and the read-only Homepage widget.
export const departments = {
    director: {label: 'Directing', primary: ['Director']},
    writer: {label: 'Writing', primary: ['Writer', 'Screenplay']},
};

export function inDepartment(credit, type) {
    const department = departments[type];
    return !department || (credit.department ? credit.department === department.label
        : department.primary.includes(credit.job));
}

export function peopleFor(movie, type) {
    const field = type + 's';
    const fallback = movie[field + '_enriched']?.length ? movie[field + '_enriched'] : movie[field] || [];
    const credits = movie.credits;
    const people = type === 'actor' ? credits?.cast : credits?.crew?.filter(person => inDepartment(person, type));
    const unique = new Map();
    for (const member of people?.length ? people : fallback) {
        // Provider-specific IDs are not TMDb person IDs. Resolve local credits by name.
        const person = typeof member === 'string' ? {name: member} :
            people?.length ? member : {...member, id: null};
        if (!person?.name) continue;
        const key = person.id || person.name;
        if (!unique.has(key)) unique.set(key, {...person, roles: new Set(), primary: false});
        const entry = unique.get(key);
        const roles = type === 'actor' ? [person.character] : [person.job, ...(person.jobs || [])];
        for (const role of roles) {
            if (!role) continue;
            entry.roles.add(role);
            if (departments[type]?.primary.includes(role)) entry.primary = true;
        }
    }
    // Keep billed cast order and put the director before assistant directors.
    return [...unique.values()].sort((a, b) => Number(b.primary) - Number(a.primary));
}
