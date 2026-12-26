/** Language of the interface. The sources are English; fr.json holds the French text for each English one, with {} for values.
    Everything on the screen passes through tr(), also messages of the server. Texts without an entry, for example names and titles, stay as they are. */
const stored = () => { try { return localStorage.getItem("lang"); } catch { return null; } };
const asked = new URLSearchParams(location.search).get("lang");
export const lang = (asked || stored()) === "fr" ? "fr" : "en";
export const LOCALE = lang === "fr" ? "fr-FR" : "en-GB";
export function setLang(l) {
  try { localStorage.setItem("lang", l); } catch { /* the address keeps it */ }
  const u = new URL(location.href); u.searchParams.set("lang", l); location.replace(u); if (u.href === location.href) location.reload();
}
const nbsp = (s) => s.replace(/ ([?!:;%»])/g, "\u00a0$1").replace(/« /g, "«\u00a0");
const exact = lang === "fr" ? await fetch("./fr.json").then((r) => r.json()).catch(() => ({})) : {};
for (const k in exact) exact[k] = nbsp(exact[k]);
// Patterns with hardly any words of their own only fit figures and known words. Otherwise they would change what people have typed.
const letters = (s) => s.replace(/[^A-Za-z]/g, "").length;
const patterns = Object.keys(exact).filter((k) => k.includes("{}")).sort((a, b) => letters(b) - letters(a) || b.split("{}").length - a.split("{}").length)
  .map((k) => [new RegExp("^" + k.split("{}").map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("([\\s\\S]+?)") + "$"), k, !letters(k.replace(/\b(to|x)\b/g, ""))]);
const DAY = /^\d+(er)? \p{L}+\.? \d{4}$/u;
const EDGE = /^([\s,.:;×/]*)([\s\S]*?)([\s,.:;×/]*)$/, memo = new Map();
const number = (s) => /^-?\d{1,3}(,\d{3})*\.\d+$|^-?\d{1,3}(,\d{3})+$/.test(s) ? Number(s.replace(/,/g, "")).toLocaleString(LOCALE, { minimumFractionDigits: (s.split(".")[1] || "").length }) : null;
export const day = (v) => new Date(v.slice(0, 10) + "T00:00").toLocaleDateString(LOCALE, { day: "numeric", month: "short", year: "numeric" }).replace(/^1 (?=\p{L})/u, lang === "fr" ? "1er " : "1 ");
const date = (s) => /^\d{4}-\d\d-\d\d$/.test(s) ? day(s) : null;
const known = (s) => exact[s] ?? (/^[a-z]/.test(s) && exact[s[0].toUpperCase() + s.slice(1)]?.replace(/^\p{Lu}(?!\p{Lu})/u, (c) => c.toLowerCase()));

function translate(s) {
  if (exact[s.trim()]) return s.replace(s.trim(), () => exact[s.trim()]);
  const [, before, text, after] = EDGE.exec(s), found = known(text) || date(text);
  if (found) return before + found + nbsp(after === ":" || after === ": " ? " " + after : after);
  if (!/[A-Za-z]{2}/.test(text)) return s;
  for (const [re, k, loose] of patterns) {
    const m = re.exec(text);
    if (!m || (loose && m.slice(2).some((v) => /[a-z]{3}/.test(v) && !known(v) && !DAY.test(v)))) continue;
    let i = 0;
    return before + exact[k].replace(/\{(\d?)\}/g, (_, n) => { const v = m[n || ++i]; return number(v) ?? tr(v); }) + after;
  }
  const parts = text.split(/(?<=[.?!]) (?=[A-Z])/);
  return parts.length > 1 ? before + parts.map(tr).join(" ") + after : s;
}
export function tr(s) {
  if (lang === "en" || typeof s !== "string") return s;
  if (!memo.has(s)) memo.set(s, translate(s));
  return memo.get(s);
}
