import { NAV, SETTINGS_ITEM } from "../nav";

const LABELS = Object.fromEntries(NAV.flatMap((g) => g.items).concat(SETTINGS_ITEM).map((i) => [i.path, i.label]));
const PATH = /(?:\/app\/[\w-]+\/)?\b((?:marketplace|scm|trace|finance|services|settings)\/[a-z-]+)(\?[\w=&-]+)?/g;

/**
 * Split a reply into text and links to workspace pages. Vici names pages by
 * path ("scm/payouts"); known ones become links carrying the page's menu name,
 * anything else stays as written.
 */
export function parseReply(text, t) {
  const clean = text.replace(/\*\*|`/g, "");
  const parts = [];
  let last = 0;
  for (const m of clean.matchAll(PATH)) {
    const label = LABELS[m[1]];
    if (!label) continue;
    if (m.index > last) parts.push({ text: clean.slice(last, m.index) });
    parts.push({ text: t(label), to: m[1] + (m[2] || "") });
    last = m.index + m[0].length;
  }
  if (last < clean.length) parts.push({ text: clean.slice(last) });
  return parts;
}

export const plainReply = (text, t) => parseReply(text, t).map((p) => p.text).join("");
