import { api } from "../api/client";

/**
 * Whole-page translation.
 *
 * The app's own wording comes from the dictionaries. Everything else on the
 * screen (what people wrote, messages from the server, wording a language has
 * no dictionary for) is found in the page itself, translated by the server and
 * swapped in place. Only the text of existing nodes changes, so React keeps
 * working; when React writes new text, the observer translates it again.
 *
 * Never sent: names, phone numbers, emails, codes, anything typed into a field,
 * table records inside a workspace, and anything marked translate="no".
 */

const SKIP = "[translate=no], script, style, noscript, code, kbd, textarea, svg, iframe, [contenteditable=true], .leaflet-container, .brand";
const ATTRS = ["placeholder", "title", "aria-label", "alt"];
const ATTR_SELECTOR = ATTRS.map((a) => `[${a}]`).join(",");
const UNITS = new Set(["ugx", "kg", "kgs", "usd", "km", "ha", "mtn", "csv", "pdf", "qr", "tundagula", "vici", "ctrl"]);
const BATCH = 30;
const PARALLEL = 3;
const STORE_MAX = 1500;

const PHONE = /(?:\+?256|\b0)[\s-]?\d(?:[\s-]?\d){7,8}/;
const CONTACT = /[\w.+-]+@[\w-]+\.\w|https?:|www\./i;
const PROPER_NAME = /^(?:\p{Lu}[\p{L}'’.-]*\s+)+\p{Lu}[\p{L}'’.-]*$/u;

/** Whether a piece of text is worth translating and safe to send. */
export function translatable(text, known) {
  const words = text.match(/\p{L}{2,}/gu);
  if (!words || text.length > 1500) return false;
  if (words.every((w) => UNITS.has(w.toLowerCase()))) return false;
  if (CONTACT.test(text) || PHONE.test(text)) return false;
  if (/^[A-Z]+-[A-Z0-9-]+$/.test(text)) return false; // batch and order codes
  return known.has(text) || !PROPER_NAME.test(text);
}

const inWorkspace = () => location.pathname.startsWith("/app/");
const signedIn = () => !!localStorage.getItem("tg_token");

export class PageTranslator {
  /** english: the app's English wording. ours: text already shown in the chosen language. */
  constructor({ english, ours }) {
    this.english = english;
    this.ours = ours;
    this.nodes = new Map(); // text node → { from, to }
    this.attrs = new Map(); // element → { attr: { from, to } }
    this.lang = "en";
    this.observer = new MutationObserver(() => this.schedule());
  }

  start(lang) {
    this.stop();
    this.lang = lang;
    this.memory = new Map(readStore(lang));
    this.failed = new Map();
    this.observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
    this.schedule();
  }

  /** Put the original text back and stop watching. */
  stop() {
    this.observer.disconnect();
    clearTimeout(this.timer);
    this.run = (this.run || 0) + 1;
    this.active = 0;
    this.queue = new Set();
    this.asked = new Set();
    for (const [node, was] of this.nodes) if (node.nodeValue === was.to) node.nodeValue = was.from;
    for (const [el, all] of this.attrs) for (const [a, was] of Object.entries(all)) if (el.getAttribute(a) === was.to) el.setAttribute(a, was.from);
    this.nodes.clear();
    this.attrs.clear();
  }

  schedule() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.sweep(), 80);
  }

  /** The translation to show now, or null after putting the text in the queue. */
  lookup(raw) {
    const text = raw.trim();
    if (!text || this.ours(text) || !translatable(text, this.english)) return null;
    const ready = this.memory.get(text);
    if (ready !== undefined) return ready === text ? null : raw.replace(text, () => ready);
    if (!this.asked.has(text) && (this.failed.get(text) || 0) < 3) this.queue.add(text);
    return null;
  }

  sweep() {
    for (const node of this.nodes.keys()) if (!node.isConnected) this.nodes.delete(node);
    for (const el of this.attrs.keys()) if (!el.isConnected) this.attrs.delete(el);
    const workspace = inWorkspace();
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => {
        if (n.nodeType === Node.TEXT_NODE) return NodeFilter.FILTER_ACCEPT;
        if (n.matches(SKIP) || (workspace && n.tagName === "TD")) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_SKIP;
      },
    });
    const changes = [];
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (this.nodes.get(node)?.to === node.nodeValue) continue;
      const from = node.nodeValue;
      const to = this.lookup(from);
      if (to !== null) changes.push(() => { this.nodes.set(node, { from, to }); node.nodeValue = to; });
    }
    for (const el of document.body.querySelectorAll(ATTR_SELECTOR)) {
      if (el.closest("[translate=no]") || (workspace && el.closest("td"))) continue;
      for (const a of ATTRS) {
        const from = el.getAttribute(a);
        if (!from || this.attrs.get(el)?.[a]?.to === from) continue;
        const to = this.lookup(from);
        if (to !== null) changes.push(() => { this.attrs.set(el, { ...this.attrs.get(el), [a]: { from, to } }); el.setAttribute(a, to); });
      }
    }
    changes.forEach((apply) => apply());
    this.send();
  }

  send() {
    while (this.queue.size && this.active < PARALLEL) {
      const texts = [...this.queue].slice(0, BATCH);
      texts.forEach((x) => { this.queue.delete(x); this.asked.add(x); });
      this.active += 1;
      this.fetch(texts, this.run);
    }
  }

  async fetch(texts, run) {
    const isPrivate = signedIn() && (inWorkspace() || location.pathname === "/");
    let wait = 0;
    let got = [];
    try {
      got = (await api.post("/vici/page/", { texts, target: this.lang, private: isPrivate })).translations;
    } catch (err) {
      wait = err.status === 429 ? 30000 : 8000;
    }
    if (run !== this.run) return;
    this.active -= 1;
    const fresh = [];
    texts.forEach((text, i) => {
      this.asked.delete(text);
      if (got[i]) {
        this.memory.set(text, got[i]);
        if (!isPrivate) fresh.push([text, got[i]]);
      } else {
        this.failed.set(text, (this.failed.get(text) || 0) + 1);
        wait = wait || 4000;
      }
    });
    if (fresh.length) writeStore(this.lang, fresh);
    this.sweep();
    if (wait) setTimeout(() => run === this.run && this.schedule(), wait);
  }
}

/* Public text is kept on the device, so a page a visitor has seen opens already translated. */
const storeKey = (lang) => `tg-tr-${lang}`;
function readStore(lang) {
  try { return JSON.parse(localStorage.getItem(storeKey(lang))) || []; } catch { return []; }
}
function writeStore(lang, entries) {
  try { localStorage.setItem(storeKey(lang), JSON.stringify([...new Map([...readStore(lang), ...entries])].slice(-STORE_MAX))); } catch { /* storage is full or off */ }
}
