import { h, createContext } from "preact";
import { useContext, useEffect, useState, useRef } from "preact/hooks";
import htm from "htm";
import { day as dayText, lang, LOCALE, tr } from "./i18n.js";

/** Every text and every spoken attribute goes through the translation. Own components get theirs translated when they draw them. */
const SPOKEN = ["aria-label", "title", "placeholder", "label"];
const draw = (type, props, ...children) => {
  if (typeof type !== "string") return h(type, props, ...children);
  for (const k of SPOKEN) if (props?.[k]) props = { ...props, [k]: tr(props[k]) };
  return h(type, props, ...(type === "pre" ? children : children.map((c) => typeof c === "string" ? tr(c) : c)));
};
export const html = htm.bind(draw);
export const Ctx = createContext(null);
export const useApp = () => useContext(Ctx);
const base = window.API_BASE.startsWith("__") ? "" : window.API_BASE;

export async function call(path, { method = "GET", body, persona, raw, file, key } = {}) {
  let r;
  try {
    r = await fetch(`${base}/api/${path}`, { method, headers: { ...(persona ? { "X-Persona": persona } : {}), ...(key ? { "Idempotency-Key": key } : {}), ...(body && !raw ? { "Content-Type": "application/json" } : {}) }, body: body && !raw ? JSON.stringify(body) : body });
  } catch { throw new Error("The server cannot be reached. Please try again in a moment."); }
  const type = r.headers.get("content-type") || "";
  if (r.ok && file) return r.blob();
  const d = type.includes("json") ? await r.json() : await r.text();
  if (!r.ok) { const e = new Error(typeof d.detail === "string" ? d.detail : "The input is not complete or not valid."); e.blocked = d.blocked; e.answered = r.status < 500; throw e; }
  return d;
}
/** Loads data again whenever path, persona or the app's version changes. */
export function useData(path) {
  const { persona, version } = useApp();
  const [state, set] = useState({});
  useEffect(() => {
    if (!path) return;
    let live = true;
    call(path, { persona }).then((data) => live && set({ data, path, version }), (e) => live && set({ error: e.message, path, version }));
    return () => { live = false; };
  }, [path, persona, version]);
  return state.path === path ? { ...state, stale: state.version !== version } : {};
}
export const money = (v, cur) => v == null ? "–" : `${Number(v).toLocaleString(LOCALE, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}${cur ? " " + cur : ""}`;
export const whole = (v) => Number(v || 0).toLocaleString(LOCALE, { maximumFractionDigits: 0 });
export const day = (v) => v ? dayText(v) : "–";
export const stamp = (v) => v ? `${day(v)}, ${v.slice(11, 16)}` : "–";
export const nice = (s) => { const t = (s || "").replace(/_/g, " ").toLowerCase(); return t.charAt(0).toUpperCase() + t.slice(1); };
const WORDS = { DPTMT_HIERARCHY: "Reporting line", PROJECT_OWNER: "Project owner", PROJECT_RUNTIME: "Chosen for this requisition", PROJECT_LEVEL: "Reporting line of the project owner", BUDGET_OVERRIDE: "Budget overrun", COST_SHARE: "Bears part of the cost", SERVICE: "Service not confirmed", TO_CONFIRM: "Service to confirm", SENT_BACK: "Sent back", ONE_OFF: "One-off purchase", LONG_TERM: "Long-term contract", AMENDMENT: "Contract change", FIXED: "Fixed price", VARIABLE: "By use", INDEXED: "Tied to an index", CEILING: "Above the approved maximum", SETTLEMENT: "Correction outside the plan", AMOUNT: "Amount differs",
  CATALOGUE: "Catalogue order", CARD: "Company card", NO_APPROVAL: "No order", BANK_MISMATCH: "Bank account differs", TAX_REVIEW: "Tax code missing", TAX_MISMATCH: "Tax differs", HYBRID_PDF: "PDF with embedded data", PAGE: "PDF or picture without data", TEXT: "PDF with text", OCR: "Scan or photo", NONE: "Typed from the page", UBL: "UBL", CII: "CII", PSFT: "PSFT", KYRIBA: "KYRIBA", OK: "Within budget", OVER: "Over budget", BLOCKED: "Blocked", NO_BUDGET: "No budget" };
export const word = (s) => WORDS[s] || nice(s);
export const why = (s) => s.level ? `${word(s.basis)}, level ${s.level}` : word(s.basis);
const TONE = { Complete: "good", Withdrawn: "", "Sent back": "warn", "Order closed": "", Terminated: "", CANCELLED: "", CLOSED: "", TERMINATED: "", WITHDRAWN: "", SENT_BACK: "warn", Rejected: "bad", Refused: "bad", "Budget blocked": "bad", "Running contract": "good", POSTED: "good", REFUSED: "bad", EXCEPTION: "warn", READY: "open", APPROVED: "good", REJECTED: "bad", PENDING: "open", ACTIVE: "good", HIGH: "bad", MEDIUM: "warn", LOW: "", OPEN: "open", ACCEPTED: "good", PROPOSED: "open", CONFIRMED: "good", RETURNED: "bad", CHANGED: "warn", FAILED: "bad", SENT: "good", QUEUED: "open" };
export const Tag = ({ s, tone }) => html`<span class=${"tag " + (tone ?? TONE[s] ?? "open")}>${/^[A-Z_]+$/.test(s) ? word(s) : s}</span>`;
export const Panel = ({ title, aside, children, flush }) => html`<section class="panel"><header><h2>${title}</h2>${aside}</header>${flush ? children : html`<div class="body">${children}</div>`}</section>`;
export const Head = ({ title, text, children }) => html`<div class="head"><div><h1>${title}</h1>${text && html`<p>${text}</p>`}</div>${children && html`<div class="row">${children}</div>`}</div>`;
export const Field = ({ label, hint, children }) => html`<label class="field"><span>${label}</span>${children}${hint && html`<small>${hint}</small>`}</label>`;
/** Columns: [title, cell(row), "num"?]. */
export const Table = ({ cols, rows, empty = "Nothing here yet.", foot, label }) => rows.length ? html`<div class="scroll" tabindex="0" role="region" aria-label=${label || "Table"}><table><thead><tr>${cols.map(([t, , c]) => html`<th class=${c} scope="col">${t}</th>`)}</tr></thead>
  <tbody>${rows.map((r) => html`<tr>${cols.map(([, f, c]) => html`<td class=${c}>${f(r)}</td>`)}</tr>`)}</tbody>${foot && html`<tfoot>${foot}</tfoot>`}</table></div>` : html`<p class="empty">${empty}</p>`;
export const Wait = ({ error }) => error ? html`<p class="note bad" role="alert">${error}</p>` : html`<p class="muted" role="status">Loading</p>`;
export function Tabs({ tabs, value, onChange, label }) {
  const move = (e) => { const i = tabs.findIndex(([k]) => k === value), d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) { onChange(tabs[(i + d + tabs.length) % tabs.length][0]); e.currentTarget.children[(i + d + tabs.length) % tabs.length].focus(); } };
  return html`<div class="tabs" role="tablist" aria-label=${label} onKeyDown=${move}>${tabs.map(([k, t]) => html`<button role="tab" type="button" aria-selected=${k === value} tabindex=${k === value ? 0 : -1} onClick=${() => onChange(k)}>${t}</button>`)}</div>`;
}
export const Txn = ({ id }) => id ? html`<a href=${"#/txn/" + id}>${id}</a>` : "–";
/** Process diagram with visited steps outlined and the open step filled. */
const cache = {};
export function Diagram({ id, seen = [], now, titles }) {
  const box = useRef();
  const [svg, set] = useState(cache[id]);
  useEffect(() => { set(cache[id]); if (!cache[id]) call(`process/${id}.svg?lang=${lang}`).then((t) => set(cache[id] = t), () => set("")); }, [id]);
  useEffect(() => {
    const el = box.current; if (!el || !svg) return;
    el.innerHTML = svg; // own file from docs/diagrams
    el.querySelectorAll("[data-node]").forEach((n) => { const k = n.dataset.node; if (seen.includes(k)) n.classList.add("seen"); if (k === now) n.classList.add("now"); if (titles?.[k]) { const t = document.createElementNS("http://www.w3.org/2000/svg", "title"); t.textContent = tr(titles[k]); n.prepend(t); n.classList.add("titled"); } });
    if (now) { const n = el.querySelector(`[data-node="${now}"]`); if (n) { const a = n.getBoundingClientRect(), b = el.getBoundingClientRect(); el.scrollLeft += a.left - b.left - b.width / 2; } }
  }, [svg, seen.join(), now]);
  return html`<div class="diagram" ref=${box} tabindex="0" role="region" aria-label="Process diagram"></div>`;
}
export const PROCESSES = [["requisition_to_order", "Requisition to order"], ["sourcing_event", "Sourcing event"], ["receive_and_confirm", "Receipt"], ["paper_intake", "Invoice without data"], ["invoice_to_voucher", "Invoice to voucher"], ["post_and_hand_over", "Posting and hand-over"], ["long_term_contract", "Long-term contract"], ["substitution", "Substitutes"], ["supervision", "Supervision"], ["log_seal", "Log seal"], ["finding_review", "Finding review"]];
