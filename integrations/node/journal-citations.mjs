/** Select net changes to the watched evidence at a single publication. */
const atom = term => term.replace(/^!/, '');

// Watch checked the entire graph. Visit every rule for either sign of the goal,
// including alternative paths that did not fire at these particular endpoints.
export function dependencies(policy, goal) {
  const parents = new Map();
  for (const { head, body } of policy.rules) {
    const key = atom(head);
    if (!parents.has(key)) parents.set(key, []);
    parents.get(key).push(...body.map(atom));
  }
  const needed = new Set([goal]);
  for (const key of needed) {
    for (const parent of parents.get(key) ?? []) needed.add(parent);
  }
  return needed;
}

export function citations(events, index, needed) {
  const added = new Set(), withdrawn = [];
  for (const id of events) {
    const event = index.get(id);
    if (event.kind === 'assert') {
      if (needed.has(atom(event.value))) added.add(id);
    } else if (needed.has(atom(index.get(event.value).value)) && !added.delete(event.value)) {
      // A fact added and withdrawn in one group changed neither endpoint.
      withdrawn.push({ id: event.value, by: id });
    }
  }
  withdrawn.sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  return { added: [...added].sort(), withdrawn };
}
