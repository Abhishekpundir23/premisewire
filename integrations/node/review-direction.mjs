/** Read one destination from an already verified get_review_cause result. */
const statuses = new Set(['supported', 'refuted', 'unknown']);
const names = ['status', 'receipt_current'];

function exact(value, keys) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Reflect.ownKeys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}

function changed(name, pair) {
  if (!Array.isArray(pair) || pair.length !== 2 || Reflect.ownKeys(pair).length !== 3 ||
      !Object.hasOwn(pair, 0) || !Object.hasOwn(pair, 1) || pair[0] === pair[1]) return false;
  return name === 'status'
    ? statuses.has(pair[0]) && statuses.has(pair[1])
    : typeof pair[0] === 'boolean' && typeof pair[1] === 'boolean';
}

export function reviewDestination(row, field) {
  if (!names.includes(field) || !exact(row, ['id', 'attention', 'cause']) ||
      typeof row.id !== 'string' || !/^[a-z][a-z0-9_-]{0,47}$/.test(row.id) ||
      row.attention !== 'new' || !exact(row.cause, ['kind', 'revision', 'fields']) ||
      row.cause.kind !== 'change') {
    throw new Error('Expected a new review change for the selected field');
  }
  const { revision, fields } = row.cause;
  // Validate both changes before releasing even one value.
  if (!Number.isInteger(revision) || revision < 2 || revision > 256 ||
      !(exact(fields, [field]) || exact(fields, names)) ||
      !Reflect.ownKeys(fields).every(key => changed(key, fields[key]))) {
    throw new Error('Missing or invalid review change');
  }
  return { id: row.id, field, revision, after: fields[field][1], now: 'unverified' };
}
