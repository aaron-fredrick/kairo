import { expect, it } from 'vitest';
import { formatSize, parseMessage } from './text.js';

it.each([
  ['hello\nyou', [['text', 'hello\nyou']]],
  ['see https://a.b/c?d=1.', [['text', 'see '], ['link', 'https://a.b/c?d=1'], ['text', '.']]],
  ['(https://a.b)', [['text', '('], ['link', 'https://a.b'], ['text', ')']]],
  ['use `a < b` here', [['text', 'use '], ['code', 'a < b'], ['text', ' here']]],
  ['```js\nlet a;\n```', [['block', 'let a;']]],
  ['`https://a.b`', [['code', 'https://a.b']]],
  ['javascript:alert(1)', [['text', 'javascript:alert(1)']]],
  ['<b>x</b>', [['text', '<b>x</b>']]],
])('splits %j into safe parts', (content, expected) => {
  expect(parseMessage(content).map(({ kind, text }) => [kind, text])).toEqual(expected);
});

it.each([
  [0, '0 B'],
  [1023, '1023 B'],
  [1536, '1.5 KB'],
  [50 * 1024 * 1024, '50 MB'],
])('describes %i bytes', (bytes, expected) => {
  expect(formatSize(bytes)).toBe(expected);
});
