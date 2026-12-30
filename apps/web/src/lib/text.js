const LINK = /https?:\/\/[^\s<>"]+/g;
const CLOSING_PUNCTUATION = /[.,;:!?'")\]]+$/;

/**
 * Split a message into parts that can be shown safely.
 *
 * @returns {{ kind: 'text' | 'link' | 'code' | 'block', text: string }[]}
 */
export function parseMessage(content) {
  const parts = [];
  // Odd pieces are what the pattern captured: code blocks, then inline code.
  content.split(/```(?:\w+\n)?([\s\S]+?)```/).forEach((piece, index) => {
    if (index % 2) parts.push({ kind: 'block', text: piece.replace(/^\n|\n$/g, '') });
    else parseInline(piece, parts);
  });
  return parts;
}

function parseInline(text, parts) {
  text.split(/`([^`\n]+)`/).forEach((piece, index) => {
    if (index % 2) parts.push({ kind: 'code', text: piece });
    else parseLinks(piece, parts);
  });
}

function parseLinks(text, parts) {
  let end = 0;
  for (const { 0: found, index } of text.matchAll(LINK)) {
    const link = found.replace(CLOSING_PUNCTUATION, '');
    if (index > end) parts.push({ kind: 'text', text: text.slice(end, index) });
    parts.push({ kind: 'link', text: link });
    end = index + link.length;
  }
  if (end < text.length) parts.push({ kind: 'text', text: text.slice(end) });
}

export function formatSize(bytes) {
  const units = ['B', 'KB', 'MB', 'GB'];
  const step = Math.min(Math.floor(Math.log2(Math.max(bytes, 1)) / 10), units.length - 1);
  const value = bytes / 1024 ** step;
  return `${value < 10 && step ? value.toFixed(1) : Math.round(value)} ${units[step]}`;
}
