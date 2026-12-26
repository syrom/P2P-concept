import { useState } from "preact/hooks";
import { call, day, Diagram, Field, Head, html, money, nice, Panel, PROCESSES, stamp, Table, Tabs, Tag, Txn, useApp, useData, Wait, whole, word } from "./lib.js";
import { tr } from "./i18n.js";
import { Asked } from "./substitutes.js";

const Items = ({ rows, empty, right }) => rows.length ? html`<ul class="list">${rows.map((t) => html`<li><a class="item" href=${"#/txn/" + t.txn_id}><strong>${t.title}</strong><span class="meta">${[t.txn_id, t.ent_code, t.supplier].filter(Boolean).join(", ")}</span><span class="right"><span class="num">${money(t.net, t.currency)}</span>${right ? right(t) : html`<${Tag} s=${t.status} />`}</span></a></li>`)}</ul>` : html`<p class="empty">${empty}</p>`;

export function Work() {
  const { me, work: w, name } = useApp();
  if (!w) return html`<${Wait} />`;
  const boss = me.roles.SUPERVISOR, roles = Object.keys(me.roles).map((r) => tr(nice(r)).toLowerCase()).join(", ");
  return html`<${Head} title=${`Work for ${me.name}`} text=${`${me.title}, ${me.ent_code}, ${me.dptmt_code}. Roles: ${roles}.`}><a class="btn main" href="#/buy">New purchase</a></${Head}>
    <${Panel} title="Waiting for you" flush><${Items} rows=${w.mine} empty="Nothing is waiting for you. Choose another person at the top to see their work." right=${(t) => html`<${Tag} s=${t.open.label} tone="open" />`} /></${Panel}>
    <${Asked} />
    ${w.price_changes ? html`<p class="note warn">${w.price_changes > 1 ? `${w.price_changes} supplier price changes need a decision.` : "1 supplier price change needs a decision."} <a href="#/contracts">Open catalogues</a></p>` : null}
    ${boss && html`<${Panel} title="Findings to review" aside=${html`<a href="#/controls">Open audit and controls</a>`} flush>${w.findings.length ? html`<ul class="list">${w.findings.map((a) => html`<li class="item"><strong>${a.rule}</strong><span class="meta">${a.detail}</span><span class="right"><${Tag} s=${a.severity} /></span></li>`)}</ul>` : html`<p class="empty">No open findings.</p>`}</${Panel}>`}
    <${Panel} title="Your own requests" flush><${Items} rows=${w.own} empty="You have not requested anything yet." /></${Panel}>
    <${Panel} title="Waiting for a supplier" aside=${html`<span class="small muted">Anyone can simulate the supplier here</span>`} flush><${Items} rows=${w.suppliers} empty="No supplier step is open." right=${(t) => html`<${Tag} s=${t.open.label} tone="" />`} /></${Panel}>`;
}

export function Txns() {
  const { data, error } = useData("txns"), { name, meta } = useApp();
  const [q, setQ] = useState(""), [ent, setEnt] = useState(""), [st, setSt] = useState("");
  if (!data) return html`<${Wait} error=${error} />`;
  const rows = data.filter((t) => (!ent || t.ent_code === ent) && (!st || (st === "open") === !!t.open) && (t.txn_id + t.title + (t.supplier || "") + (t.scenario || "")).toLowerCase().includes(q.toLowerCase()));
  return html`<${Head} title="Transactions" text="One number follows a purchase from the first request to the voucher in PSFT." />
    <div class="grid2"><${Field} label="Search"><input type="search" value=${q} onInput=${(e) => setQ(e.target.value)} placeholder="Title, supplier or test case" /></${Field}><${Field} label="Entity"><select onChange=${(e) => setEnt(e.target.value)}><option value="">All</option>${meta.ents.map((e) => html`<option value=${e.ent_code}>${e.ent_code}, ${e.name}</option>`)}</select></${Field}><${Field} label="Status"><select onChange=${(e) => setSt(e.target.value)}><option value="">All</option><option value="open">With an open step</option><option value="done">Without an open step</option></select></${Field}></div>
    <section class="panel"><${Table} label="Transactions" rows=${rows} empty="No transaction matches." cols=${[["No.", (t) => html`<${Txn} id=${t.txn_id} />`], ["Title", (t) => t.title], ["Entity", (t) => t.ent_code], ["Supplier", (t) => t.supplier || "–"], ["Net", (t) => money(t.net, t.currency), "num"], ["Test case", (t) => t.scenario || "–"], ["Status", (t) => html`<${Tag} s=${t.status} />`], ["Waiting for", (t) => t.open ? (t.open.role === "SUPPLIER" ? "Supplier" : t.open.people.map(name).join(", ")) : "–"]]} /></section>`;
}

export function Contracts() {
  const { data, error } = useData("contracts"), { act, me, busy, meta } = useApp();
  if (!data) return html`<${Wait} error=${error} />`;
  const buyer = me.roles.PURCHASER;
  return html`<${Head} title="Contracts and catalogues" text="Framework contracts feed catalogues. Long-term contracts create their instalments by themselves." />
    <${Panel} title="Contracts" flush><${Table} label="Contracts" rows=${data.contracts} cols=${[["Contract", (k) => html`${k.title}<br /><span class="muted">${k.contract_id}, ${k.ent_code}</span>`], ["Type", (k) => word(k.contract_type)], ["Price", (k) => k.contract_type === "FRAMEWORK" ? "Catalogue" : word(k.price_model)], ["Supplier", (k) => k.supplier], ["End date", (k) => day(k.end_date)], ["Next instalment", (k) => day(k.next_due)], ["Used", (k) => money(k.used, k.currency), "num"], ["Maximum", (k) => money(k.ceiling_amount, k.currency), "num"], ["Status", (k) => html`<${Tag} s=${k.contract_type === "AMENDMENT" ? (k.status === "DRAFT" ? "DRAFT" : "Closed") : k.status === "ENDED" && k.end_date > meta.now ? "Fully invoiced" : k.status} />`], ["Case", (k) => html`<${Txn} id=${k.txn_id} />`]]} /></${Panel}>
    <${Indexes} rows=${data.indexes} />
    ${data.catalogues.map((c) => html`<${Panel} title=${c.name} aside=${html`<div class="row"><span class="small muted">${c.source === "API" ? "Updated online from the supplier" : "Maintained by hand"}, last ${stamp(c.last_sync)}</span>${c.source === "API" && buyer ? html`<button class="btn" disabled=${busy} onClick=${() => act(`catalogues/${c.catalogue_id}/sync`, {}, (r) => r.changes ? `${r.changes} price changes received.` : "No new prices.")}>Fetch prices</button>` : null}</div>`} flush>
      ${c.changes.filter((x) => x.status === "PROPOSED").map((x) => html`<div class="note warn row" style="border-radius:0"><span>${`${x.name}: ${money(x.old_price)} to ${money(x.new_price, c.currency)}`}</span>${buyer && html`<button class="btn" disabled=${busy} onClick=${() => act("changes/" + x.change_id, { yes: true }, "Price accepted.")}>Accept</button><button class="btn" disabled=${busy} onClick=${() => act("changes/" + x.change_id, { yes: false }, "Price kept.")}>Keep old price</button>`}</div>`)}
      <${Table} label=${c.name} rows=${c.items} cols=${[["Article", (i) => i.name], ["Number", (i) => i.sku], ["Category", (i) => meta.categories.find((x) => x.category_code === i.category_code)?.name], ["Delivery", (i) => `${i.lead_days} days`, "num"], ["Net price", (i) => money(i.price, c.currency), "num"]]} />
      ${c.source === "MANUAL" && buyer ? html`<${ItemForm} cat=${c.catalogue_id} />` : null}</${Panel}>`)}`;
}
function Indexes({ rows }) {
  const { act, busy, me, meta } = useApp(), [d, set] = useState({ index_code: rows[0]?.index_code });
  const f = (k) => (e) => set({ ...d, [k]: e.target.value }), quarters = [...new Set(rows.flatMap((x) => x.values.map((v) => v.period)))].sort().reverse().slice(0, 8);
  const send = async (e) => { e.preventDefault(); if (await act("index-values", d, (r) => `Value recorded. Contracts recalculated: ${r.contracts}.`)) set({ index_code: d.index_code }); };
  return html`<${Panel} title="Index values for price clauses" aside=${html`<span class="small muted">Published values cannot be changed</span>`} flush><${Table} label="Index values" rows=${rows} cols=${[["Index", (x) => html`<a href=${x.source_url} target="_blank" rel="noreferrer">${x.index_code}</a><br /><span class="muted">${x.name}, ${x.publisher}</span>`], ...quarters.map((q) => [q, (x) => money(x.values.find((v) => v.period === q)?.index_value), "num"])]} />
    ${me.roles.ACCOUNTANT ? html`<details style="padding:1rem 1.25rem;border-top:1px solid var(--line)"><summary>Record a published value</summary><form class="grid2" style="margin-top:1rem;align-items:end" onSubmit=${send}><${Field} label="Index"><select value=${d.index_code} onChange=${f("index_code")}>${rows.map((x) => html`<option value=${x.index_code}>${x.index_code}</option>`)}</select></${Field}><${Field} label="Quarter"><input required pattern="[0-9]{4}-Q[1-4]" placeholder="2026-Q3" value=${d.period || ""} onInput=${f("period")} /></${Field}><${Field} label="Value"><input type="number" min="0.01" step="any" required value=${d.value || ""} onInput=${f("value")} /></${Field}><${Field} label="Published on"><input type="date" required max=${meta.now.slice(0, 10)} value=${d.published_on || ""} onInput=${f("published_on")} /></${Field}><button class="btn" disabled=${busy}>Record value</button></form></details>` : html`<p class="empty">Accountants record new values. Purchasers cannot, because they own the contracts.</p>`}</${Panel}>`;
}
function ItemForm({ cat }) {
  const { act, busy, meta } = useApp();
  const [d, set] = useState({ category_code: "OFFICE" });
  const f = (k) => (e) => set({ ...d, [k]: e.target.value });
  return html`<details style="padding:1rem 1.25rem;border-top:1px solid var(--line)"><summary>Add or change an article</summary><form class="grid2" style="margin-top:1rem;align-items:end" onSubmit=${async (e) => { e.preventDefault(); if (await act(`catalogues/${cat}/items`, d, "Article saved.")) set({ category_code: d.category_code }); }}>
    <${Field} label="Article number"><input required value=${d.sku || ""} onInput=${f("sku")} /></${Field}><${Field} label="Name"><input required value=${d.name || ""} onInput=${f("name")} /></${Field}><${Field} label="Category"><select value=${d.category_code} onChange=${f("category_code")}>${meta.categories.map((c) => html`<option value=${c.category_code}>${c.name}</option>`)}</select></${Field}><${Field} label="Net price"><input type="number" min="0.01" step="0.01" required value=${d.price || ""} onInput=${f("price")} /></${Field}><button class="btn" disabled=${busy}>Save article</button></form></details>`;
}

export function Finance() {
  const { data: d, error } = useData("finance"), { name, refresh, persona, setToast } = useApp();
  const [tab, setTab] = useState("inv");
  if (!d) return html`<${Wait} error=${error} />`;
  const load = async (e) => { const f = e.target.files[0]; e.target.value = ""; if (!f) return; try { const r = await call("invoices/import", { method: "POST", raw: true, body: f, persona }); refresh(); location.hash = "#/txn/" + r.txn_id; setToast({ text: `${r.invoice_id} was read.`, tone: "good" }); } catch (x) { setToast({ text: x.message, tone: "bad" }); } };
  return html`<${Head} title="Invoices and postings" text="PSFT pays and KYRIBA executes. This system prepares the voucher and stops there."><label class="btn">Import e-invoice<input class="skip" type="file" accept=".xml,.pdf" onChange=${load} /></label></${Head}>
    <${Tabs} label="Finance views" value=${tab} onChange=${setTab} tabs=${[["inv", "Invoices"], ["tax", "Tax by code"], ["acc", "Accruals"], ["fa", "Assets"], ["msg", "Hand-over"]]} />
    <section class="panel">${tab === "inv" ? html`<${Table} label="Invoices" rows=${d.invoices} cols=${[["Invoice", (i) => html`${i.supplier_invoice_no}<br /><span class="muted">${i.invoice_id}</span>`], ["Case", (i) => html`<${Txn} id=${i.txn_id} />`], ["Entity", (i) => i.ent_code], ["Supplier", (i) => i.supplier], ["Type", (i) => nice(i.doc_type)], ["Payment", (i) => word(i.payment_type)], ["Gross", (i) => money(i.gross_amount, i.currency), "num"], ["Due", (i) => day(i.due_date)], ["Status", (i) => html`<${Tag} s=${i.status} />`]]} />`
    : tab === "tax" ? html`<${Table} label="Tax" rows=${d.tax} cols=${[["Entity", (x) => x.ent_code], ["Code", (x) => x.tax_code], ["Treatment", (x) => nice(x.treatment)], ["Rate", (x) => `${x.rate} %`, "num"], ["Base", (x) => money(x.base, x.currency), "num"], ["Tax", (x) => money(x.tax, x.currency), "num"], ["Recoverable", (x) => money(x.recoverable, x.currency), "num"], ["Legal basis", (x) => x.legal_ref]]} />`
    : tab === "acc" ? html`<${Table} label="Accruals" rows=${d.accruals} empty="Everything received has been invoiced." cols=${[["Case", (x) => html`<${Txn} id=${x.txn_id} />`], ["Entity", (x) => x.ent_code], ["Supplier", (x) => x.supplier], ["Received, not invoiced", (x) => `${whole(x.qty)} × ${x.description}`], ["Local / group account", (x) => `${x.local_acct} / ${x.group_acct}`], ["Amount", (x) => money(x.amount, x.currency), "num"], ["In EUR", (x) => money(x.amount_eur), "num"]]} />`
    : tab === "fa" ? html`<${Table} label="Assets" rows=${d.assets} cols=${[["Asset", (x) => html`${x.description}<br /><span class="muted">${x.asset_id}</span>`], ["Case", (x) => html`<${Txn} id=${x.txn_id} />`], ["Entity", (x) => x.ent_code], ["Class", (x) => nice(x.asset_class)], ["Cost", (x) => money(x.cost, x.currency), "num"], ["Life", (x) => `${x.useful_life_months} months`, "num"]]} />`
    : html`<${Table} label="Messages" rows=${d.messages} cols=${[["To", (m) => word(m.target)], ["Content", (m) => nice(m.message_type)], ["Document", (m) => m.ref_id], ["Case", (m) => html`<${Txn} id=${m.txn_id} />`], ["Created", (m) => stamp(m.created_at)], ["Status", (m) => html`<${Tag} s=${m.status} tone="good" />`]]} />`}</section>`;
}

export function Budgets() {
  const { data, error } = useData("budgets");
  const [year, setYear] = useState(2026);
  if (!data) return html`<${Wait} error=${error} />`;
  const pct = (v, b) => `width:${Math.max(0, Math.min(100, 100 * v / b.amount_eur))}%`;
  return html`<${Head} title="Budgets" text="A request reserves budget, an order commits it, and a posted invoice uses it. All amounts are net in EUR."><${Field} label="Year"><select value=${year} onChange=${(e) => setYear(+e.target.value)}><option>2026</option><option>2027</option></select></${Field}></${Head}>
    <${Panel} title=${`Budgets ${year}`} aside=${html`<div class="key"><span><i style="background:#13465a"></i>Invoiced</span><span><i style="background:#5b9ab3"></i>Ordered</span><span><i style="background:#a9cbd8"></i>Requested</span></div>`} flush><${Table} label="Budgets" rows=${data.filter((b) => b.fiscal_year === year)} cols=${[["Budget", (b) => html`${b.code}<br /><span class="muted">${b.ent_code}, ${b.dimension === "PROJ" ? "project" : "department"}</span>`], ["Use", (b) => html`<div class="bar" role="img" aria-label=${`${whole(100 * (b.actual + b.ordered + b.requested) / b.amount_eur)} percent used`}><i class="a" style=${pct(b.actual, b)}></i><i class="o" style=${pct(b.ordered, b)}></i><i class="r" style=${pct(b.requested, b)}></i></div>`], ["Budget", (b) => whole(b.amount_eur), "num"], ["Invoiced", (b) => whole(b.actual), "num"], ["Ordered", (b) => whole(b.ordered), "num"], ["Requested", (b) => whole(b.requested), "num"], ["Free", (b) => html`<strong>${whole(b.available)}</strong>`, "num"], ["If exceeded", (b) => b.overrun_policy === "BLOCK" ? "Stop" : "Extra approval"]]} /></${Panel}>`;
}

export function Controls() {
  const { data: d, error } = useData("controls"), { me, act, busy, name, setPersona, meta } = useApp();
  const [tab, setTab] = useState("find");
  if (!d) return html`<${Wait} error=${error} />`;
  const boss = me.roles.SUPERVISOR, sup = meta.people.filter((p) => p.roles.SUPERVISOR);
  const open = d.alerts.filter((a) => a.status === "OPEN"), done = d.alerts.filter((a) => a.status !== "OPEN");
  return html`<${Head} title="Audit and controls" text="Internal audit and legal can check everything here without asking IT.">${boss ? html`<button class="btn main" disabled=${busy} onClick=${() => act("controls/run", {}, "Controls ran and closed days were sealed.")}>Run controls</button>` : sup.map((p) => html`<button class="btn" onClick=${() => setPersona(p.person_id)}>Work as ${p.name}</button>`)}</${Head}>
    <div class=${"note row " + (d.chain.ok ? "good" : "bad")} style="justify-content:space-between"><span><strong>${d.chain.ok ? `The log is intact. ${d.chain.checked} entries checked.` : `The log was changed at entry ${d.chain.broken_seq}.`}</strong> ${d.chain.ok ? "Every fingerprint fits the entry before it." : "Its content no longer matches the stored fingerprint."}</span>${boss && html`<button class="btn" disabled=${busy} onClick=${() => act("controls/tamper", { yes: !d.tampered })}>${d.tampered ? "Undo the change" : "Demo: change one entry secretly"}</button>`}</div>
    <${Tabs} label="Control views" value=${tab} onChange=${setTab} tabs=${[["find", `Findings (${open.length})`], ["log", "Latest log entries"], ["seal", "Daily seals"], ["ai", `AI proposals (${d.ai.length})`], ["rules", "Rules and roles"]]} />
    ${tab === "find" ? html`<${Panel} title="Open findings" flush>${open.length ? html`<ul class="list">${open.map((a) => html`<${Finding} a=${a} boss=${boss} key=${a.alert_id} />`)}</ul>` : html`<p class="empty">No open findings.</p>`}</${Panel}>${done.length ? html`<${Panel} title="Reviewed" flush><${Table} label="Reviewed findings" rows=${done} cols=${[["Finding", (a) => a.rule], ["Case", (a) => html`<${Txn} id=${a.txn_id} />`], ["Conclusion", (a) => a.conclusion], ["Reviewed by", (a) => name(a.reviewed_by)]]} /></${Panel}>` : null}`
    : tab === "log" ? html`<section class="panel"><${Table} label="Log" rows=${d.events} cols=${[["No.", (e) => e.seq, "num"], ["Time", (e) => stamp(e.occurred_at)], ["Who", (e) => name(e.actor_id)], ["What", (e) => e.action], ["Case", (e) => html`<${Txn} id=${e.txn_id} />`], ["Fingerprint", (e) => html`<span class="mono">${e.hash.slice(0, 16)}</span>`]]} /></section>`
    : tab === "seal" ? html`<${Panel} title="Daily seals" aside=${html`<span class="small muted">The target system adds a qualified time stamp to each seal</span>`} flush><${Table} label="Seals" rows=${d.anchors} cols=${[["Day", (x) => day(x.anchor_date)], ["Up to entry", (x) => x.last_seq, "num"], ["Seal (Merkle root)", (x) => html`<span class="mono">${x.root_hash}</span>`]]} /></${Panel}>`
    : tab === "ai" ? html`<section class="panel"><${Table} label="AI proposals" rows=${d.ai} empty="No AI proposal yet. Describe a need under New purchase." cols=${[["Input", (a) => a.input_text], ["Person", (a) => name(a.person_id)], ["Model", (a) => a.model], ["Confidence", (a) => `${Math.round(a.confidence * 100)} %`, "num"], ["Outcome", (a) => html`<${Tag} s=${a.outcome} />`]]} /></section>`
    : html`<${Panel} title="Rules in force" flush><${Table} label="Rules" rows=${d.policies} cols=${[["Rule", (p) => p.description], ["Value", (p) => whole(p.num_value), "num"]]} /></${Panel}><${Panel} title="Approval levels" flush><${Table} label="Approval levels" rows=${d.levels} cols=${[["Level", (l) => l.level], ["Who", (l) => ["Direct manager", "Also the next manager up", "Also the second manager up"][l.level - 1] || "Also the following manager up"], ["Net total above", (l) => money(l.above_eur, "EUR"), "num"], ["Entities", (l) => l.ents]]} /></${Panel}><${Panel} title="Conflicting roles" flush><${Table} label="Conflicting roles" rows=${d.role_conflicts} empty="Nobody holds two conflicting roles in the same entity." cols=${[["Person", (p) => p.name], ["Entity", (p) => p.ent_code], ["Roles", (p) => p.roles]]} /></${Panel}>`}`;
}
function Finding({ a, boss }) {
  const { act, busy } = useApp();
  const [note, setNote] = useState("");
  return html`<li class="item"><strong>${a.rule}</strong><span class="meta">${a.detail} ${a.txn_id ? html`<a href=${"#/txn/" + a.txn_id}>${a.txn_id}</a>` : null}</span><span class="right"><${Tag} s=${a.severity} /></span>
    ${boss && html`<details style="grid-column:1/-1"><summary>Review</summary><div class="row" style="margin-top:.5rem"><label style="flex:1 1 260px"><span class="small">Conclusion</span><input value=${note} onInput=${(e) => setNote(e.target.value)} /></label><button class="btn" disabled=${busy} style="align-self:end" onClick=${() => act("controls/alerts/" + a.alert_id, { yes: false, note }, "Closed without issue.")}>No issue</button><button class="btn danger" disabled=${busy} style="align-self:end" onClick=${() => act("controls/alerts/" + a.alert_id, { yes: true, note }, "Confirmed. Corrective action needed.")}>Confirm finding</button></div></details>`}</li>`;
}

export function Processes() {
  const { data: d, error } = useData("scenarios"), { act, busy, name } = useApp();
  const [p, set] = useState("requisition_to_order"), [ask, setAsk] = useState(false);
  if (!d) return html`<${Wait} error=${error} />`;
  const nodes = d.nodes[p] || {}, titles = Object.fromEntries(Object.entries(nodes).map(([k, v]) => [k, `Test cases: ${v.join(", ")}`]));
  const start = async (c) => { const r = await act(`scenarios/${c}/start`, {}, (x) => `${x.txn_id} started.`); if (r) location.hash = "#/txn/" + r.txn_id; };
  return html`<${Head} title="Processes and tests" text="Every standard purchase is a test case. Start one and play it step by step, or take over any step yourself.">${ask ? html`<span>All changes will be lost.</span><button class="btn danger" disabled=${busy} onClick=${async () => { await act("reset", {}, "The demo data is back to its start."); setAsk(false); }}>Reset now</button><button class="btn" onClick=${() => setAsk(false)}>Cancel</button>` : html`<button class="btn" onClick=${() => setAsk(true)}>Reset demo data</button>`}</${Head}>
    <${Panel} title="Test cases" flush><${Table} label="Test cases" rows=${d.scenarios} cols=${[["No.", (s) => s.code], ["Purchase", (s) => html`<strong>${s.name}</strong><br /><span class="muted">${s.shows.map(tr).join(", ")}</span>`], ["Entity", (s) => s.ent_code], ["Requester", (s) => s.who ? name(s.who) : "None"], ["Runs", (s) => s.runs.map((r) => html`<div style="white-space:nowrap"><${Txn} id=${r.txn_id} /> <${Tag} s=${r.status} /></div>`)], ["", (s) => html`<button class="btn" disabled=${busy} aria-label=${`Start ${s.code} ${s.name}`} onClick=${() => start(s.code)}>Start again</button>`]]} /></${Panel}>
    <${Panel} title="Process diagrams" aside=${html`<div class="key"><span><i style="border:3px solid #1c5b73"></i>Reached by a test case (point at a step to see which)</span></div>`} flush><${Tabs} label="Processes" tabs=${PROCESSES} value=${p} onChange=${set} /><${Diagram} key=${p} id=${p} seen=${p === "supervision" ? ["apply_substitutes", "run_controls", "verify_chain", "anchor"] : p === "substitution" ? ["name_substitute", "accept_substitute", "activate"] : Object.keys(nodes)} titles=${titles} /></${Panel}>`;
}
