import React, { createContext, useContext, useState, useEffect, useCallback, useMemo } from "react";
import { api } from "../api/client";
import { PageTranslator } from "../i18n/live";
import en from "../i18n/en.json";
import lg from "../i18n/lg.json";
import sw from "../i18n/sw.json";
import { track } from "../utils/activity";

const DICTS = { en, lg, sw };
const BUILT_IN = [
  { code: "en", name: "English", native: "English" },
  { code: "lg", name: "Luganda", native: "Luganda" },
  { code: "sw", name: "Swahili", native: "Kiswahili" },
];
const ENGLISH = new Set(Object.values(en));

const savedLang = () => (typeof window !== "undefined" && localStorage.getItem("tg-lang")) || "en";

// Outside React so translate() can be used by plain modules too.
let current = savedLang();
let phrases = {}; // {English wording: translation} for languages without a dictionary
const shown = new Set(); // wording already in the chosen language

const isShown = (text) => {
  if (shown.has(text)) return true;
  for (const s of shown) if (s.length > 4 && text.includes(s)) return true; // "Abalimi · 12"
  return false;
};
const translator = typeof window !== "undefined" ? new PageTranslator({ english: ENGLISH, ours: isShown }) : null;

function wording(key) {
  if (current === "en") return [en[key], true];
  const own = DICTS[current]?.[key] ?? phrases[en[key]];
  return own === undefined ? [en[key], false] : [own, true];
}

export function translate(key, vars) {
  const [found, own] = wording(key);
  let str = found ?? key;
  if (vars && typeof str === "string") {
    for (const [k, v] of Object.entries(vars)) str = str.replaceAll(`{{${k}}}`, String(v));
  }
  if (own && current !== "en" && typeof str === "string") {
    if (shown.size > 5000) shown.clear();
    shown.add(str.trim());
  }
  return str;
}

const I18nContext = createContext(null);

/* The languages people can pick. Vici still hears the others. */
const MENU = ["en", "lg", "nyn", "sw"];

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(current);
  const [languages, setLanguages] = useState(BUILT_IN);
  const [revision, setRevision] = useState(0); // bumped when phrases arrive, so every label is drawn again

  const setLang = useCallback((next) => {
    track("feature", `language.${next}`);
    current = next;
    phrases = {};
    shown.clear();
    localStorage.setItem("tg-lang", next);
    setLangState(next);
  }, []);

  useEffect(() => {
    api.get("/vici/languages/").then((list) => {
      const menu = MENU.map((c) => list.find((l) => l.code === c)).filter(Boolean);
      if (!menu.length) return;
      setLanguages(menu);
      if (!menu.some((l) => l.code === current)) setLang("en");
    }).catch(() => { if (!DICTS[current]) setLang("en"); });
  }, [setLang]);

  const live = !!languages.find((l) => l.code === lang)?.live;
  useEffect(() => {
    if (lang === "en" || !live) return undefined;
    let alive = true;
    const begin = () => alive && translator.start(lang);
    api.get(`/vici/phrases/${lang}/`).then((found) => {
      if (!alive) return;
      phrases = found;
      setRevision((r) => r + 1);
    }).catch(() => {}).finally(() => setTimeout(begin)); // after React has drawn the phrases
    return () => { alive = false; translator.stop(); };
  }, [lang, live]);

  useEffect(() => {
    document.documentElement.lang = lang;
    document.title = `TundaGula | ${translate("nav.tagline")}`;
  }, [lang, revision]);

  const value = useMemo(() => {
    const word = (prefix, name) => {
      const key = `${prefix}.${String(name).toLowerCase()}`;
      return en[key] === undefined ? name : translate(key);
    };
    return {
      lang, setLang, languages,
      t: (key, vars) => translate(key, vars),
      tu: (unit) => (unit ? word("unit", unit) : ""),
      tp: (name) => (name ? word("produce", name) : ""),
    };
    // `revision` gives every label a new t() once phrases have loaded
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang, setLang, languages, revision]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used within <I18nProvider>");
  return ctx;
}
