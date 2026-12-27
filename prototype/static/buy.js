import { useEffect, useMemo, useState } from "preact/hooks";
import { call, Field, Head, html, money, nice, Panel, Tag, useApp, useData, Wait, why, word } from "./lib.js";

const blank = () => ({ description: "", category_code: "", qty: 1, unit_price: "" });
const PAY = [["STANDARD", "Invoice, paid in the ERP pay cycle"], ["CARD", "Company card"], ["DIRECT_DEBIT", "Direct debit"], ["RECURRING", "Recurring invoice"]];

/** One line may be charged to several departments or projects of the entity. */
function Split({ l, n, d, ent, set }) {
  const { meta } = useApp(), rows = l.shares || [], sum = rows.reduce((a, s) => a + Number(s.pct || 0), 0);
  const put = (i, x) => set(rows.map((s, j) => j === i ? { ...s, ...x } : s)), fresh = (pct) => ({ dptmt_code: d.dptmt_code, proj_code: d.proj_code || "", pct });
  if (!rows.length) return html`<div><button type="button" class="btn small" aria-label=${`Split the cost of line ${n}`} onClick=${() => set([fresh(50), fresh(50)])}>Split the cost</button></div>`;
  return html`<fieldset><legend style="margin-bottom:.5rem">${`Split of line ${n}: ${sum} % of 100 %`}</legend><div class="stack">${rows.map((s, i) => html`<div class="row" style="align-items:end">
    <${Field} label="DPTMT_CODE"><select value=${s.dptmt_code} onChange=${(e) => put(i, { dptmt_code: e.target.value })}>${meta.dptmts.filter((x) => x.ent_code === ent.ent_code).map((x) => html`<option value=${x.dptmt_code} selected=${x.dptmt_code === s.dptmt_code}>${x.dptmt_code}</option>`)}</select></${Field}>
    <${Field} label="PROJ_CODE"><select value=${s.proj_code} onChange=${(e) => put(i, { proj_code: e.target.value })}><option value="">None</option>${meta.projects.map((x) => html`<option value=${x.proj_code} selected=${x.proj_code === s.proj_code}>${x.proj_code}</option>`)}</select></${Field}>
    <${Field} label="Percent"><input type="number" min="0.01" max="100" step="0.01" required style="max-width:7rem" value=${s.pct} onInput=${(e) => put(i, { pct: e.target.value })} /></${Field}>
    <button type="button" class="btn" aria-label=${`Remove share ${i + 1} of line ${n}`} onClick=${() => set(rows.length > 2 ? rows.filter((_, j) => j !== i) : [])}>Remove</button></div>`)}
    <div><button type="button" class="btn" onClick=${() => set([...rows, fresh("")])}>Add share</button></div></div></fieldset>`;
}
export function Buy({ id }) {
  const { meta, me, persona, act, busy, name } = useApp();
  const buyer = !!me.roles.PURCHASER;
  const [d, set] = useState({ mode: "free", basis: "DPTMT", lines: [blank()], payment_type: "STANDARD", approvers: [], plan: { start: "2026-12-01", months: 1, count: 12, amount: "", category_code: "RENT" }, price: { model: "FIXED" } });
  const [text, setText] = useState(""), [ai, setAi] = useState(), [check, setCheck] = useState({});
  const reg = useData("contracts"), old = useData(id ? "txns/" + id : null).data;
  const up = (x) => set((o) => ({ ...o, ...x }));
  useEffect(() => { up({ site_id: "", dptmt_code: me.dptmt_code, ent_code: me.ent_code, proj_code: "", approvers: [], supplier_id: "", mode: "free", basis: "DPTMT", lines: [blank()] }); setAi(); }, [persona]);
  useEffect(() => { // a new version starts with the content of the earlier one
    const r = old?.requisition;
    if (r) up({ mode: old.lines.some((l) => l.item_id) ? "catalogue" : "free", title: r.title, justification: r.justification, ent_code: r.ent_code, dptmt_code: r.dptmt_code, proj_code: r.proj_code || "", basis: r.coding_basis, supplier_id: r.supplier_id || "", payment_type: r.payment_type, advance_pct: r.advance_pct, site_id: meta.sites.find((s) => s.site_id === r.site_id)?.is_default ? "" : r.site_id, needed_by: r.needed_by && r.needed_by.slice(0, 10) >= meta.now.slice(0, 10) ? r.needed_by.slice(0, 10) : "",
      approvers: [...new Set(old.approvals.filter((a) => a.basis === "PROJECT_RUNTIME").map((a) => a.approver_id))], replaces_pr_id: r.pr_id,
      lines: old.lines.map((l) => ({ ...(l.item_id ? { item_id: l.item_id, qty: Number(l.qty) } : { description: l.description, category_code: l.category_code, qty: Number(l.qty), unit_price: l.unit_price, local_acct: l.local_acct }), shares: old.shares.filter((s) => s.line_no === l.line_no).map((s) => ({ dptmt_code: s.dptmt_code, proj_code: s.proj_code || "", pct: Number(s.pct) })) })) });
  }, [old?.txn_id, persona]);
  const ent = meta.ents.find((e) => e.ent_code === (d.ent_code || me.ent_code));
  const ents = buyer ? me.roles.PURCHASER : [me.ent_code];
  const cats = (reg.data?.catalogues || []).filter((c) => c.ent_code === ent.ent_code);
  const contract = d.mode === "contract", shop = d.mode === "catalogue";
  const project = meta.projects.find((p) => p.proj_code === d.proj_code);
  const need = useMemo(() => {
    const n = { title: d.title, justification: d.justification, ent_code: ent.ent_code, site_id: d.site_id || null, dptmt_code: d.dptmt_code, proj_code: d.proj_code || null, coding_basis: d.basis, approvers: d.basis === "PROJ" ? d.approvers : null, supplier_id: shop ? null : d.supplier_id || null, payment_type: d.payment_type, advance_pct: contract || shop ? 0 : d.advance_pct || 0, suggestion_id: ai?.suggestion_id, needed_by: contract ? null : d.needed_by || null, replaces_pr_id: d.replaces_pr_id || null };
    if (contract) return { ...n, lines: [], plan: d.plan, price: d.price, mandate_ref: d.mandate_ref, ifrs16_scope: !!d.ifrs16_scope, notice_days: d.notice_days };
    const lines = d.lines.filter((l) => l.item_id || l.description || l.unit_price !== "").map((l) => l.item_id ? { item_id: l.item_id, qty: l.qty, shares: l.shares } : { ...l, unit_price: l.unit_price === "" ? null : l.unit_price });
    return { ...n, lines };
  }, [d, ai, ent]);
  useEffect(() => {
    let live = true;
    const t = setTimeout(() => call("requisitions/preview", { method: "POST", persona, body: { ...need, title: need.title || "Draft", justification: need.justification || "Draft" } }).then((data) => live && setCheck(data.problem ? { error: data.problem } : { data }), (e) => live && setCheck({ error: e.message })), 300);
    return () => { live = false; clearTimeout(t); };
  }, [JSON.stringify(need), persona]);
  const line = (i, x) => up({ lines: d.lines.map((l, j) => j === i ? { ...l, ...x } : l) });
  const ask = async (e) => {
    e.preventDefault();
    const r = await act("ai/intake", { text });
    if (!r) return;
    setAi(r);
    const item = r.lines.some((l) => l.item_id);
    up({ mode: item ? "catalogue" : "free", title: r.title, supplier_id: r.supplier_id || "", lines: r.lines.map((l) => ({ ...l, category_code: l.category_code || "", unit_price: l.unit_price ?? "" })) });
  };
  const send = async (e) => { e.preventDefault(); const r = await act("requisitions", need, (x) => `${x.txn_id} was submitted.`); if (r) location.hash = "#/txn/" + r.txn_id; };
  const p = check.data, h = p?.head;
  const price = (x) => set((o) => ({ ...o, price: { ...o.price, ...x } })), model = d.price.model, index = reg.data?.indexes.find((x) => x.index_code === d.price.index_code);
  const pickIndex = (code) => price({ index_code: code, base_period: reg.data?.indexes.find((x) => x.index_code === code)?.values[0]?.period });
  const mode = (m) => up({ mode: m, lines: [m === "catalogue" ? { item_id: "", qty: 1 } : blank()], payment_type: m === "contract" ? "RECURRING" : "STANDARD", basis: m === "contract" ? "DPTMT" : d.basis });
  return html`<${Head} title=${d.replaces_pr_id ? `New version of ${d.replaces_pr_id}` : "New purchase"} text="Describe what you need, or fill in the form. Accounts, budget and approvers are worked out while you type." />
  <${Panel} title="Describe it in one sentence" aside=${html`<span class="small muted">${meta.ai_model ? "Language model: " + meta.ai_model : "Built-in rules stand in for the language model"}</span>`}>
    <form class="row" onSubmit=${ask}><label style="flex:1 1 320px"><span class="skip">Your need</span><input value=${text} onInput=${(e) => setText(e.target.value)} placeholder="25 safety vests at 29.50 EUR each" minlength="3" required /></label><button class="btn" disabled=${busy}>Create draft</button></form>
    ${ai && html`<div class="note small"><strong>Draft with ${Math.round(ai.confidence * 100)} % confidence. Please check it.</strong><ul>${ai.reasons.map((r) => html`<li>${r}</li>`)}</ul></div>`}
  </${Panel}>
  <form class="two" onSubmit=${send}><div class="stack">
    <${Panel} title="What"><fieldset><legend class="skip">Type of purchase</legend><div class="row">${[["free", "One-off purchase"], ["catalogue", "From a catalogue"], ...(buyer ? [["contract", "Long-term contract"]] : [])].map(([k, t]) => html`<label class="check"><input type="radio" name="mode" checked=${d.mode === k} onChange=${() => mode(k)} />${t}</label>`)}</div></fieldset>
      <div class="grid2"><${Field} label="Title"><input required value=${d.title || ""} onInput=${(e) => up({ title: e.target.value })} /></${Field}><${Field} label="Business reason"><input required value=${d.justification || ""} onInput=${(e) => up({ justification: e.target.value })} /></${Field}></div>
      ${contract ? html`<div class="grid2">
        <${Field} label="Category"><select value=${d.plan.category_code} onChange=${(e) => up({ plan: { ...d.plan, category_code: e.target.value } })}>${meta.categories.filter((c) => c.supply_type === "SERVICES").map((c) => html`<option value=${c.category_code}>${c.name}</option>`)}</select></${Field}>
        <${Field} label="First instalment"><input type="date" required value=${d.plan.start} onInput=${(e) => up({ plan: { ...d.plan, start: e.target.value } })} /></${Field}>
        <${Field} label="Rhythm"><select value=${d.plan.months} onChange=${(e) => up({ plan: { ...d.plan, months: +e.target.value } })}>${[[1, "Monthly"], [3, "Quarterly"], [6, "Half-yearly"], [12, "Yearly"]].map(([v, t]) => html`<option value=${v}>${t}</option>`)}</select></${Field}>
        <${Field} label="Number of instalments"><input type="number" min="1" max="240" required value=${d.plan.count} onInput=${(e) => up({ plan: { ...d.plan, count: e.target.value } })} /></${Field}>
        <${Field} label=${model === "FIXED" ? "Net amount per instalment" : "Expected net amount per instalment"}><input type="number" min="0.01" step="0.01" required value=${d.plan.amount} onInput=${(e) => up({ plan: { ...d.plan, amount: e.target.value } })} /></${Field}>
        <${Field} label="Notice period in days"><input type="number" min="0" value=${d.notice_days || 90} onInput=${(e) => up({ notice_days: e.target.value })} /></${Field}>
        ${d.payment_type === "DIRECT_DEBIT" && html`<${Field} label="Direct debit mandate"><input value=${d.mandate_ref || ""} onInput=${(e) => up({ mandate_ref: e.target.value })} /></${Field}>`}
        <label class="check"><input type="checkbox" checked=${d.ifrs16_scope} onChange=${(e) => up({ ifrs16_scope: e.target.checked })} />Send to lease accounting for review (IFRS 16)</label></div>
        <fieldset><legend>How is the price set?</legend><div class="row">${[["FIXED", "Fixed amount"], ["VARIABLE", "By use, for example electricity"], ["INDEXED", "Tied to an index, for example rent"]].map(([k, t]) => html`<label class="check"><input type="radio" name="model" checked=${model === k} onChange=${() => { price({ model: k }); if (k === "INDEXED" && !d.price.index_code) pickIndex(reg.data?.indexes[0]?.index_code); }} />${t}</label>`)}</div></fieldset>
        ${model === "VARIABLE" && html`<div class="grid2"><${Field} label="Accepted difference in percent" hint="An invoice further away from the expected amount goes to a purchaser."><input type="number" min="1" step="any" required value=${d.price.range_pct ?? ""} onInput=${(e) => price({ range_pct: e.target.value })} /></${Field}><${Field} label="Maximum for the whole contract, net" hint="Approval is for this amount. Empty means expected total plus the accepted difference."><input type="number" min="0.01" step="0.01" value=${d.price.ceiling ?? ""} onInput=${(e) => price({ ceiling: e.target.value })} /></${Field}></div>`}
        ${model === "INDEXED" && html`<div class="grid2"><${Field} label="Index"><select value=${d.price.index_code} onChange=${(e) => pickIndex(e.target.value)}>${(reg.data?.indexes || []).map((x) => html`<option value=${x.index_code} selected=${x.index_code === d.price.index_code}>${x.index_code}, ${x.name}</option>`)}</select></${Field}><${Field} label="Base quarter in the contract"><select value=${d.price.base_period} onChange=${(e) => price({ base_period: e.target.value })}>${(index?.values || []).map((v) => html`<option value=${v.period} selected=${v.period === d.price.base_period}>${v.period}: ${money(v.index_value)}</option>`)}</select></${Field}>
          <${Field} label="First adjustment on" hint="Then once a year. Empty means one year after the first instalment."><input type="date" value=${d.price.first_revision || ""} onInput=${(e) => price({ first_revision: e.target.value })} /></${Field}><${Field} label="Highest yearly increase in percent" hint="The approval covers increases up to this limit."><input type="number" min="0" step="any" required value=${d.price.max_increase_pct ?? ""} onInput=${(e) => price({ max_increase_pct: e.target.value })} /></${Field}></div>`}`
      : html`<div class="stack">${d.lines.map((l, i) => html`<div class="line">${shop
          ? html`<${Field} label="Article"><select required value=${l.item_id} onChange=${(e) => line(i, { item_id: e.target.value })}><option value="">Choose an article</option>${cats.map((c) => html`<optgroup label=${c.name}>${c.items.filter((x) => x.active).map((x) => html`<option value=${x.item_id} selected=${x.item_id === l.item_id}>${x.name}, ${money(x.price, c.currency)}</option>`)}</optgroup>`)}</select></${Field}><span></span>`
          : html`<${Field} label="Description"><input required value=${l.description} onInput=${(e) => line(i, { description: e.target.value })} /></${Field}><${Field} label="Category"><select required value=${l.category_code} onChange=${(e) => line(i, { category_code: e.target.value })}><option value="">Choose</option>${meta.categories.map((c) => html`<option value=${c.category_code} selected=${c.category_code === l.category_code}>${c.name}</option>`)}</select></${Field}>`}
          <${Field} label="Quantity"><input type="number" min="0.01" step="any" required value=${l.qty} onInput=${(e) => line(i, { qty: e.target.value })} /></${Field}>
          ${shop ? html`<span></span>` : html`<${Field} label="Net unit price"><input type="number" min="0" step="0.01" required value=${l.unit_price} onInput=${(e) => line(i, { unit_price: e.target.value })} /></${Field}>`}
          <button type="button" class="btn" disabled=${d.lines.length === 1} aria-label=${`Remove line ${i + 1}`} onClick=${() => up({ lines: d.lines.filter((_, j) => j !== i) })}>Remove</button></div><${Split} l=${l} n=${i + 1} d=${d} ent=${ent} set=${(shares) => line(i, { shares })} />`)}
        <div><button type="button" class="btn" onClick=${() => up({ lines: [...d.lines, shop ? { item_id: "", qty: 1 } : blank()] })}>Add line</button>${shop && !cats.length && reg.data ? html`<p class="muted small">${ent.ent_code} has no catalogue in the demo data.</p>` : null}</div></div>`}
      ${!shop && html`<${Field} label="Supplier" hint=${contract ? null : "Leave empty above the sourcing threshold. The purchaser then runs a sourcing event."}><select value=${d.supplier_id} onChange=${(e) => up({ supplier_id: e.target.value })}><option value="">No supplier yet</option>${meta.suppliers.map((s) => html`<option value=${s.supplier_id} selected=${s.supplier_id === d.supplier_id}>${s.name} (${s.country}, ${s.currency})</option>`)}</select></${Field}>`}
    </${Panel}>
    <${Panel} title="Coding and approval"><div class="grid2">
      ${!contract && html`<${Field} label="Wanted by" hint="Its year decides on the budget. Empty means as soon as possible."><input type="date" min=${meta.now.slice(0, 10)} value=${d.needed_by || ""} onInput=${(e) => up({ needed_by: e.target.value })} /></${Field}>`}
      ${buyer && html`<${Field} label="Entity"><select value=${ent.ent_code} onChange=${(e) => up({ ent_code: e.target.value, site_id: "", dptmt_code: meta.dptmts.find((x) => x.ent_code === e.target.value)?.dptmt_code })}>${ents.map((e) => html`<option selected=${e === ent.ent_code} value=${e}>${e}, ${meta.ents.find((x) => x.ent_code === e).name}</option>`)}</select></${Field}>`}
      <${Field} label="Delivery address" hint="It decides on the tax of goods."><select value=${d.site_id || ""} onChange=${(e) => up({ site_id: e.target.value })}>${meta.sites.filter((s) => s.ent_code === ent.ent_code).map((s) => html`<option value=${s.is_default ? "" : s.site_id} selected=${s.is_default ? !d.site_id : s.site_id === d.site_id}>${s.name}</option>`)}</select></${Field}>
      <${Field} label="DPTMT_CODE"><select value=${d.dptmt_code} onChange=${(e) => up({ dptmt_code: e.target.value })}>${meta.dptmts.filter((x) => x.ent_code === ent.ent_code).map((x) => html`<option value=${x.dptmt_code} selected=${x.dptmt_code === d.dptmt_code}>${x.dptmt_code}, ${x.name}</option>`)}</select></${Field}>
      <${Field} label=${ent.proj_code_mandatory ? `PROJ_CODE, mandatory in ${ent.ent_code}` : "PROJ_CODE"}><select required=${ent.proj_code_mandatory} value=${d.proj_code} onChange=${(e) => { const pr = meta.projects.find((x) => x.proj_code === e.target.value); up({ proj_code: e.target.value, basis: pr ? d.basis : "DPTMT", approvers: pr ? pr.approvers.map((a) => a.person_id) : [] }); }}><option value="">None</option>${meta.projects.filter((x) => x.active).map((x) => html`<option value=${x.proj_code}>${x.proj_code}, ${x.name}</option>`)}</select></${Field}>
      ${!shop && html`<${Field} label="Payment type"><select value=${d.payment_type} onChange=${(e) => up({ payment_type: e.target.value })}>${PAY.filter(([k]) => contract ? k !== "CARD" : k !== "RECURRING").map(([k, t]) => html`<option value=${k} selected=${k === d.payment_type}>${t}</option>`)}</select></${Field}>`}
      ${!shop && !contract && html`<${Field} label="Advance payment in percent"><input type="number" min="0" max="99" value=${d.advance_pct || 0} onInput=${(e) => up({ advance_pct: e.target.value })} /></${Field}>`}</div>
      ${project && !contract && html`<fieldset><legend>Who approves?</legend><div class="row"><label class="check"><input type="radio" name="basis" checked=${d.basis === "DPTMT"} onChange=${() => up({ basis: "DPTMT" })} />Reporting line of the department</label><label class="check"><input type="radio" name="basis" checked=${d.basis === "PROJ"} onChange=${() => up({ basis: "PROJ" })} />Project team, chosen for this requisition</label></div>
        ${d.basis === "PROJ" && html`<p class="small muted">${name(project.owner_id)} approves as project owner. Add people from any entity:</p><div class="grid2">${meta.people.filter((x) => x.roles.APPROVER && x.person_id !== persona && x.person_id !== project.owner_id).map((x) => html`<label class="check"><input type="checkbox" checked=${d.approvers.includes(x.person_id)} onChange=${(e) => up({ approvers: e.target.checked ? [...d.approvers, x.person_id] : d.approvers.filter((y) => y !== x.person_id) })} />${x.name}, ${x.ent_code}</label>`)}</div>`}</fieldset>`}
    </${Panel}></div>
    <aside class="side"><${Panel} title="What will happen">${check.error ? html`<p class="note warn" role="status">${check.error}</p>` : !p ? html`<${Wait} />` : html`
      <dl class="facts"><div><dt>${p.terms ? "Expected total, net" : "Total, net"}</dt><dd><strong>${money(h.total_net, h.currency)}</strong>${p.terms ? html`<br /><span class="small muted">Maximum ${money(p.terms.ceiling_amount, h.currency)}. It decides on the approval levels.</span>` : null}${h.currency !== "EUR" ? html`<br /><span class="small muted">${money(h.total_eur, "EUR")}</span>` : null}</dd></div><div><dt>Budget</dt><dd><${Tag} s=${h.budget_result} tone=${{ OK: "good", BLOCKED: "bad" }[h.budget_result] || "warn"} />${p.budgets.filter((b) => b.state).map((b) => html`<br /><span class="small muted">${p.budgets.length > 1 ? b.state.code + ": " : ""}${money(b.state.available, "EUR")} free in ${b.state.fiscal_year}</span>`)}</dd></div></dl>
      ${p.needs_rfq && html`<p class="note small">Above the sourcing threshold. After approval, the purchaser asks several suppliers for offers.</p>`}
      <div><h3>Approval route</h3>${p.steps.length ? html`<ol class="route" style="margin-top:.75rem">${p.steps.map((s, i) => html`<li><span class="dot">${i + 1}</span><div>${name(s.acting_id)}<div class="small muted">${why(s)}${s.acting_id !== s.approver_id ? `, substitute for ${name(s.approver_id)}` : ""}</div></div></li>`)}</ol>` : html`<p class="note bad small">The budget of this department blocks the purchase.</p>`}</div>
      <div><h3>Accounts</h3><ul class="small">${p.lines.map((l) => html`<li>${l.local_acct} local, ${l.group_acct} group${meta.group_accts.find((g) => g.group_acct === l.group_acct)?.acct_type === "ASSET" ? ", asset" : ""}</li>`)}</ul></div>`}
      <button class="btn main" disabled=${busy || !p}>Submit requisition</button></${Panel}></aside></form>`;
}
