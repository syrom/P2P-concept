import { render } from "preact";
import { useCallback, useEffect, useRef, useState } from "preact/hooks";
import { call, Ctx, day, html } from "./lib.js";
import { lang, setLang, tr } from "./i18n.js";
import { Buy } from "./buy.js";
import { Trace } from "./trace.js";
import { Reading } from "./reading.js";
import { Substitutes } from "./substitutes.js";
import { Budgets, Contracts, Controls, Finance, Processes, Txns, Work } from "./pages.js";

const NAV = [["work", "My work", Work], ["buy", "New purchase", Buy], ["txns", "Transactions", Txns], ["contracts", "Contracts and catalogues", Contracts], ["finance", "Invoices and postings", Finance],
  ["budgets", "Budgets", Budgets], ["substitutes", "Substitutes", Substitutes], ["controls", "Audit and controls", Controls], ["processes", "Processes and tests", Processes]];
const ROLE = { REQUESTER: "Requester", APPROVER: "Approver", PURCHASER: "Purchaser", ACCOUNTANT: "Accountant", SUPERVISOR: "Audit" };
const main = (p) => ["SUPERVISOR", "ACCOUNTANT", "PURCHASER", "APPROVER"].find((r) => p.roles[r]) || "REQUESTER";
const read = () => location.hash.slice(2).split("/").filter(Boolean);

function App() {
  const [meta, setMeta] = useState(), [error, setError] = useState(), [persona, setPersona] = useState("camille"), [version, setVersion] = useState(0);
  const [route, setRoute] = useState(read), [toast, setToast] = useState(), [work, setWork] = useState(), [busy, setBusy] = useState(false);
  const page = useRef(), running = useRef(false), lost = useRef({});
  useEffect(() => { const f = () => { setRoute(read()); window.scrollTo(0, 0); page.current?.focus({ preventScroll: true }); }; addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); }, []);
  useEffect(() => { call("meta").then(setMeta, (e) => setError(e.message)); }, [version]);
  useEffect(() => { let live = true; call("work", { persona }).then((w) => live && setWork(w), () => {}); return () => { live = false; }; }, [persona, version]);
  useEffect(() => { if (toast && toast.tone !== "bad") { const t = setTimeout(() => setToast(null), 6000); return () => clearTimeout(t); } }, [toast]);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  /** Runs one action as the current person. Returns the result, or undefined after showing the error. */
  const act = useCallback(async (path, body, done) => {
    if (running.current) return;  // second click before the button is grey
    running.current = true; setBusy(true);
    // The same request after a lost connection keeps its key, so the server does not carry it out twice.
    const what = JSON.stringify([persona, path, body]), key = lost.current[what] ||= Array.from(crypto.getRandomValues(new Uint32Array(4)), (n) => n.toString(16).padStart(8, "0")).join("");
    try { const r = await call(path, { method: "POST", body: body || {}, persona, key }); delete lost.current[what]; setToast(done ? { text: typeof done === "function" ? done(r) : done, tone: "good" } : null); refresh(); return r ?? true; }
    catch (e) { if (e.answered) delete lost.current[what]; setToast({ text: (e.blocked ? tr("Blocked and recorded as a finding. ") : "") + tr(e.message), tone: "bad" }); if (e.blocked) refresh(); }
    finally { running.current = false; setBusy(false); }
  }, [persona]);
  if (error && !meta) return html`<div class="boot"><p class="note bad">${error}</p><p style="margin-top:1rem"><button class="btn" onClick=${() => location.reload()}>Try again</button></p></div>`;
  if (!meta) return html`<p class="boot" role="status">Loading the prototype</p>`;
  const me = meta.people.find((p) => p.person_id === persona), key = route[0] || "work";
  const Page = key === "txn" ? Trace : key === "reading" ? Reading : (NAV.find(([k]) => k === key) || NAV[0])[2];
  const open = (work?.mine.length || 0) + (work?.findings.length || 0) + (work?.asked.length || 0) + (work?.pages.length || 0);
  const groups = Object.keys(ROLE).map((r) => [r, meta.people.filter((p) => main(p) === r)]);
  const name = (id) => meta.people.find((p) => p.person_id === id)?.name || meta.suppliers.find((s) => s.supplier_id === id)?.name || { SYSTEM: "P2P system", SUPPLIER: "Supplier" }[id] || id;
  return html`<${Ctx.Provider} value=${{ meta, me, persona, setPersona, version, refresh, act, busy, name, work, setToast }}>
    <a class="skip" href="#main" onClick=${(e) => { e.preventDefault(); page.current.focus(); }}>Skip to content</a>
    <div class="shell">
      <div class="top"><div class="brand"><svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="6" fill="#1c5b73"/><path d="M9 8h14v16l-3.5-2-3.5 2-3.5-2L9 24zM12 13h8M12 17h8" fill="none" stroke="#fff" stroke-width="2"/></svg><span>COMP Purchase-to-Pay</span></div>
        <span class="clock">Prototype, demo date ${day(meta.now)}</span>
        <div class="who"><label for="lang" class="skip">Language</label><select id="lang" class="lang" value=${lang} onChange=${(e) => setLang(e.target.value)}><option value="en" lang="en">English</option><option value="fr" lang="fr">Français</option></select><label for="persona">Working as</label><select id="persona" value=${persona} onChange=${(e) => setPersona(e.target.value)}>${groups.map(([r, ps]) => html`<optgroup label=${ROLE[r]}>${ps.map((p) => html`<option value=${p.person_id} selected=${p.person_id === persona}>${p.name}, ${p.ent_code}, ${p.title}</option>`)}</optgroup>`)}</select></div></div>
      <nav class="nav" aria-label="Main"><ul>${NAV.map(([k, t]) => html`<li><a href=${"#/" + k} aria-current=${k === key || (key === "txn" && k === "txns") || (key === "reading" && k === "work") ? "page" : undefined}>${t}${k === "work" && open ? html`<span class="count" aria-label=${`${open} open`}>${open}</span>` : null}</a></li>`)}</ul></nav>
      <main id="main" tabindex="-1" ref=${page}><${Page} key=${key + (route[1] || "")} id=${route[1]} /></main>
    </div>
    ${toast && html`<div class=${"note toast " + toast.tone} role=${toast.tone === "bad" ? "alert" : "status"}><span>${tr(toast.text)}</span><button aria-label="Close message" onClick=${() => setToast(null)}>×</button></div>`}
  </${Ctx.Provider}>`;
}
document.documentElement.lang = lang;
document.getElementById("app").textContent = "";
render(html`<${App} />`, document.getElementById("app"));
