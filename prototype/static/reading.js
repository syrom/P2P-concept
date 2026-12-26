import { useEffect, useState } from "preact/hooks";
import { call, Field, Head, html, Panel, stamp, Tag, useApp, useData, Wait, word } from "./lib.js";
import { tr } from "./i18n.js";

const TYPES = [["INVOICE", "Invoice"], ["CREDIT_NOTE", "Credit note"], ["ADVANCE", "Advance invoice"]];
const COLS = [["description", "Description"], ["qty", "Quantity"], ["unit_price", "Unit price"], ["net", "Net"], ["rate", "Tax %"], ["po_line_no", "Order line"]];
const EMPTY = Object.fromEntries(COLS.map(([k]) => [k, ""]));
const text = (v) => v == null ? "" : String(v);

/** The page on the left, the proposed values on the right. The person decides, the reader only proposes. */
export function Reading({ id }) {
  const { data: r, error } = useData("readings/" + id);
  return r ? html`<${Compare} key=${r.reading_id + r.status} r=${r} />` : html`<${Wait} error=${error} />`;
}

function Compare({ r }) {
  const { meta, me, act, busy, name, setToast, persona } = useApp();
  const p = r.proposal, open = r.status === "OPEN", mine = open && (r.ent_code ? (me.roles.ACCOUNTANT || []).includes(r.ent_code) : !!me.roles.ACCOUNTANT);
  const [d, set] = useState(() => r.confirmed || { ...Object.fromEntries(Object.entries(p.fields || {}).map(([k, x]) => [k, text(x.value)])), lines: (p.lines || []).map((l) => Object.fromEntries(COLS.map(([k]) => [k, text(l[k].value)]))) });
  const [mark, setMark] = useState(null), [reason, setReason] = useState("");
  const f = p.fields || {}, changed = (k) => text(d[k]) !== text(f[k]?.value);
  const doubt = (x) => x?.value != null && x.conf < r.sure;
  const hint = (k) => !open ? null : changed(k) ? "Changed by you" : f[k]?.note || (doubt(f[k]) ? "Read with doubt. Please check it" : null);
  const own = (k) => ({ disabled: !mine, value: text(d[k]), "aria-describedby": undefined, class: open && !changed(k) && doubt(f[k]) ? "doubt" : "", onFocus: () => setMark(f[k]?.box || null), onInput: (e) => set({ ...d, [k]: e.target.value }) });
  const input = (k, label, more = {}) => html`<${Field} label=${label} hint=${hint(k)}><input ...${own(k)} ...${more} /></${Field}>`;
  const pick = (k, label, rows) => html`<${Field} label=${label} hint=${hint(k)}><select ...${own(k)}><option value="">Choose</option>${rows.map(([v, t]) => html`<option value=${v} selected=${v === d[k]}>${t}</option>`)}</select></${Field}>`;
  const line = (i, k, v) => set({ ...d, lines: d.lines.map((l, n) => n === i ? { ...l, [k]: v } : l) });
  const typed = ["supplier_id", "iban", "currency", "net", "tax", "gross", "doc_type", "order_ref", "contract_ref"].some(changed);
  const done = async (body, said) => { const x = await act(`readings/${r.reading_id}/check`, body, said); if (x?.txn_id) location.hash = "#/txn/" + x.txn_id; };
  const original = async () => { try { const file = await call(`readings/${r.reading_id}/original`, { persona, file: true }), a = document.createElement("a"); a.href = URL.createObjectURL(file); a.download = `${r.reading_id}.${file.type.split("/")[1]}`; a.click(); URL.revokeObjectURL(a.href); } catch (x) { setToast({ text: x.message, tone: "bad" }); } };
  return html`<${Head} title=${`Page ${r.reading_id}`} text=${[`Arrived ${stamp(r.received_at)}`, word(r.method), r.txn_id && r.ent_code].filter(Boolean).map((x) => tr(x)).join(", ")}><${Tag} s=${r.status} />${r.txn_id && html`<a class="btn" href=${"#/txn/" + r.txn_id}>${`Open ${r.txn_id}`}</a>`}<button class="btn" onClick=${original}>Download original</button></${Head}>
    ${!open && r.checked_by && html`<p class="note">${`Compared by ${name(r.checked_by)}, ${stamp(r.checked_at)}.`}${r.second_person ? html` <span>Another accountant releases the invoice, because values were typed by hand.</span>` : null}</p>`}
    ${open && !mine && html`<p class="note warn">Only accountants of this entity can confirm the values.</p>`}
    ${open && r.hints.length ? html`<ul class="note warn stack small">${r.hints.map((x) => html`<li>${x}</li>`)}</ul>` : null}
    <div class="compare"><${Pages} r=${r} mark=${mark} doubts=${open ? Object.entries(f).filter(([k, x]) => x.box && doubt(x) && !changed(k)).map(([, x]) => x.box) : []} />
    <form class="stack" onSubmit=${(e) => { e.preventDefault(); done({ accept: true, values: d }, "The values are confirmed. The invoice is being checked."); }}>
      <${Panel} title="Values on the page" aside=${html`<span class="small muted">Click a field to see its place on the page</span>`}>
        <div class="grid2">${pick("doc_type", "Type", TYPES)}${input("number", "Invoice number", { required: true })}${input("issue_date", "Invoice date", { type: "date", required: true })}
          ${pick("supplier_id", "Supplier", meta.suppliers.map((s) => [s.supplier_id, `${s.name}, ${s.country}`]))}${pick("ent_code", "Entity", meta.ents.map((e) => [e.ent_code, `${e.ent_code}, ${e.name}`]))}
          ${input("order_ref", "Order number")}${input("contract_ref", "Contract number")}${d.doc_type === "CREDIT_NOTE" && input("corrects", "Corrects invoice")}${input("iban", "Bank account (IBAN)")}
          ${pick("currency", "Currency", meta.fx.map((x) => [x.currency, x.currency]))}${input("net", "Net", { inputmode: "decimal", required: true })}${input("tax", "Tax", { inputmode: "decimal", required: true })}${input("gross", "Total", { inputmode: "decimal", required: true })}</div>
      </${Panel}>
      <${Panel} title="Lines" flush><div class="scroll" tabindex="0" role="region" aria-label="Lines"><table class="edit"><thead><tr>${COLS.map(([k, t]) => html`<th scope="col" class=${k === "description" ? "" : "num"}>${t}</th>`)}${mine && html`<th><span class="skip">Remove</span></th>`}</tr></thead>
        <tbody>${d.lines.map((l, i) => html`<tr>${COLS.map(([k, t]) => html`<td class=${"c-" + k}><input aria-label=${`${tr(t)}, ${tr("line")} ${i + 1}`} disabled=${!mine} class=${open && doubt(p.lines?.[i]?.[k]) && text(p.lines[i][k].value) === text(l[k]) ? "doubt" : ""} inputmode=${k === "description" ? "text" : "decimal"} value=${text(l[k])} onFocus=${() => setMark(p.lines?.[i]?.[k]?.box || null)} onInput=${(e) => line(i, k, e.target.value)} /></td>`)}
          ${mine && html`<td><button type="button" class="btn" aria-label=${`Remove line ${i + 1}`} onClick=${() => set({ ...d, lines: d.lines.filter((_, n) => n !== i) })}>×</button></td>`}</tr>`)}</tbody></table></div>
        <div class="body">${!d.lines.length && html`<p class="muted">No lines were found. Please add them from the page.</p>`}${mine && html`<div><button type="button" class="btn" onClick=${() => set({ ...d, lines: [...d.lines, { ...EMPTY }] })}>Add line</button></div>`}
          ${open && r.order_lines.length ? html`<details><summary>${`Lines of order ${r.order_lines[0].po_id}`}</summary><ul class="small" style="margin-top:.5rem">${r.order_lines.map((l) => html`<li>${`${l.line_no}: ${Number(l.qty)} × ${l.description}, ${Number(l.unit_price)}`}</li>`)}</ul></details>` : null}</div></${Panel}>
      ${mine && html`<${Panel} title="Decision">${typed && html`<p class="note warn small">You changed the supplier, the bank account, the currency or an amount. Another accountant will have to release this invoice.</p>`}
        <div><button class="btn main" disabled=${busy}>Confirm the values</button></div>
        <${Field} label="Or return the page: what is missing or wrong?"><input value=${reason} onInput=${(e) => setReason(e.target.value)} /></${Field}>
        <div><button type="button" class="btn danger" disabled=${busy || !reason.trim()} onClick=${() => done({ accept: false, reason }, r.txn_id ? "Returned. The supplier is informed." : "Closed. Please inform the sender yourself.")}>Return page</button></div></${Panel}>`}
    </form></div>`;
}

/** The pages as pictures, with the place of the current field and of doubtful values. Boxes are shares of the page: [page, left, top, right, bottom]. */
function Pages({ r, mark, doubts }) {
  const { persona } = useApp(), count = r.proposal.pages?.length || 0;
  const [src, set] = useState([]), [bad, setBad] = useState(null);
  useEffect(() => {
    let live = true; const urls = [];
    (async () => { for (let n = 1; n <= count; n++) { const u = URL.createObjectURL(await call(`readings/${r.reading_id}/page/${n}.png`, { persona, file: true })); urls.push(u); if (!live) { URL.revokeObjectURL(u); return; } set([...urls]); } })().catch((e) => live && setBad(e.message));
    return () => { live = false; urls.forEach((u) => URL.revokeObjectURL(u)); };
  }, [r.reading_id, persona]);
  const at = ([, a, b, c, e], cls) => html`<span class=${cls} style=${`left:${a * 100 - 0.4}%;top:${b * 100 - 0.3}%;width:${(c - a) * 100 + 0.8}%;height:${(e - b) * 100 + 0.6}%`}></span>`;
  return html`<div class="pages" tabindex="0" role="region" aria-label="Original page">${bad && html`<p class="note bad">${bad}</p>`}${!src.length && !bad && html`<p class="muted" role="status">Loading</p>`}
    ${src.map((u, i) => html`<figure class="page"><img src=${u} alt=${`Page ${i + 1} of the original`} />${doubts.filter((b) => b[0] === i + 1).map((b) => at(b, "spot doubt"))}${mark && mark[0] === i + 1 && at(mark, "spot")}</figure>`)}</div>`;
}
