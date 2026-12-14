/** Combine three judgments into a proposal. The host still checks confirmation and access. */
import { isProxy } from 'node:util/types';
import { scopeRequest } from './scope.mjs';

const keys = ['status', 'receipt', 'clarify'];
const values = new Set(['yes', 'no', 'unsure']);

export function proposeScope(caseId, baseline, judgments) {
  if (judgments === null || typeof judgments !== 'object' || isProxy(judgments) ||
      ![Object.prototype, null].includes(Object.getPrototypeOf(judgments)) ||
      Reflect.ownKeys(judgments).length !== keys.length) {
    throw new Error('Expected exactly three scope judgments');
  }
  const answers = keys.map(key => {
    const value = Object.getOwnPropertyDescriptor(judgments, key)?.value;
    if (!values.has(value)) throw new Error(`Expected yes, no or unsure for ${key}`);
    return value;
  });
  const [status, receipt, clarify] = answers;
  let select = 'clarify';
  if (clarify === 'no' && !answers.includes('unsure')) {
    if (status === 'yes') select = receipt === 'yes' ? 'both' : 'status';
    else if (receipt === 'yes') select = 'receipt';
  }
  return scopeRequest(caseId, baseline, select);
}
