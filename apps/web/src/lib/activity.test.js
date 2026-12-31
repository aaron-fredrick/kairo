import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import { describeActivity, KNOWN_ACTIONS } from './activity.js';

const admin = { id: 1, username: 'admin' };
const mia = { id: 2, username: 'mia' };

it.each([
  [{ action: 'signed_in', actor: mia }, 'mia signed in'],
  [{ action: 'sign_in_failed', target: mia }, 'Someone tried to sign in as mia with a wrong password'],
  [{ action: 'member_banned', actor: admin, target: mia, detail: 'spam' }, 'admin banned mia: spam'],
  [{ action: 'member_banned', actor: admin, target: mia }, 'admin banned mia'],
  [{ action: 'member_kicked', actor: null, target: mia }, 'Someone removed mia'],
  [{ action: 'poll_closed', actor: mia }, 'mia: poll closed'],
])('describes %j', (entry, expected) => {
  expect(describeActivity(entry)).toBe(expected);
});

it('knows every action that core records', () => {
  const models = new URL('../../../core/kairo_core/modules/audit/models.py', import.meta.url);
  const recorded = [...readFileSync(models, 'utf-8').matchAll(/^ {4}[A-Z_]+ = "(\w+)"/gm)];
  expect(recorded.map(([, action]) => action).sort()).toEqual([...KNOWN_ACTIONS].sort());
});
