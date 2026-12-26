import { useState } from "preact/hooks";
import { day, Field, Head, html, Panel, Table, Tag, useApp } from "./lib.js";

const TASK = { APPROVAL: "Approvals", RECEIPT: "Receipts" };
const STATE = { PROPOSED: "Waiting for answer", ACCEPTED: "Being activated", ACTIVE: "Active", DECLINED: "Declined", ENDED: "Ended" };
const TONES = { PROPOSED: "open", ACCEPTED: "open", ACTIVE: "good", DECLINED: "bad", ENDED: "" };
const state = (d, now) => d.status === "ACTIVE" && d.valid_from > now.slice(0, 10) ? "Starts later" : STATE[d.status];
const add = (iso, n) => { const d = new Date(iso.slice(0, 10) + "T12:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };

/** Requests that wait for the answer of the person who works. Also shown under "My work". */
export function Asked() {
  const { work, act, busy, name } = useApp();
  return work?.asked.length ? html`<${Panel} title="You are asked to stand in" flush><ul class="list">${work.asked.map((d) => html`<li class="item"><strong>${TASK[d.task]} for ${name(d.delegator_id)}</strong>
    <span class="meta">${day(d.valid_from)} to ${day(d.valid_to)}. ${d.task === "APPROVAL" ? "You decide on the purchases which wait for this person." : "You confirm deliveries of this person's purchases, except those you approve."}</span>
    <span class="right"><span class="row"><button class="btn main" disabled=${busy} onClick=${() => act(`delegations/${d.delegation_id}/answer`, { yes: true }, "You are now the substitute for this period.")}>Accept</button><button class="btn" disabled=${busy} onClick=${() => act(`delegations/${d.delegation_id}/answer`, { yes: false }, "Declined.")}>Decline</button></span></span></li>`)}</ul></${Panel}>` : null;
}

export function Substitutes() {
  const { meta, me, act, busy, name } = useApp(), staff = meta.people.filter((p) => p.manager_id === me.person_id);
  const rows = meta.delegations, now = meta.now, open = (d) => ["PROPOSED", "ACTIVE"].includes(d.status);
  const may = (d) => open(d) && [d.delegator_id, d.delegate_id, meta.people.find((p) => p.person_id === d.delegator_id)?.manager_id].includes(me.person_id);
  return html`<${Head} title="Substitutes" text="Name who decides or confirms deliveries while you are away. A substitute never fills two places in the same purchase." />
    <${Asked} />
    <${Panel} title="Name a substitute"><${NameForm} key=${me.person_id} staff=${staff} /></${Panel}>
    <${Panel} title="All substitutions" aside=${html`<span class="small muted">Everybody can see who stands in for whom</span>`} flush><${Table} label="Substitutions" rows=${rows} cols=${[["Absent", (d) => name(d.delegator_id)], ["Substitute", (d) => name(d.delegate_id)], ["For", (d) => TASK[d.task]],
      ["Period", (d) => html`<span class="nowrap">${day(d.valid_from)} to<br />${day(d.valid_to)}</span>`], ["Named by", (d) => name(d.named_by)], ["Decisions", (d) => d.decisions, "num"], ["Status", (d) => html`<${Tag} s=${state(d, now)} tone=${TONES[d.status]} />`],
      ["", (d) => may(d) ? html`<button class="btn" disabled=${busy} aria-label=${`End substitution of ${name(d.delegator_id)}`} onClick=${() => act(`delegations/${d.delegation_id}/end`, {}, d.status === "ACTIVE" && d.task === "APPROVAL" && d.valid_from <= now.slice(0, 10) ? "Ended. Open approvals went back." : "Ended.")}>End</button>` : null]]} /></${Panel}>`;
}

function NameForm({ staff }) {
  const { meta, me, act, busy, name } = useApp(), today = meta.now.slice(0, 10);
  const [d, set] = useState({ delegator_id: me.person_id, task: me.roles.APPROVER ? "APPROVAL" : "RECEIPT", valid_from: today, valid_to: add(today, 14) });
  const away = meta.people.find((p) => p.person_id === d.delegator_id), f = (k) => (e) => set({ ...d, [k]: e.target.value });
  const above = []; for (let m = away.manager_id; m; m = meta.people.find((p) => p.person_id === m)?.manager_id) above.push(m);
  const task = away.roles.APPROVER ? d.task : "RECEIPT";
  const can = meta.people.filter((p) => p !== away && (task === "APPROVAL" ? p.roles.APPROVER : p.ent_code === away.ent_code && !above.includes(p.person_id)));
  const pick = can.some((p) => p.person_id === d.delegate_id) ? d.delegate_id : "";
  const send = async (e) => { e.preventDefault(); if (await act("delegations", { ...d, task, delegate_id: pick }, `${name(pick)} is asked to accept.`)) set({ ...d, delegate_id: "" }); };
  return html`<form class="stack" onSubmit=${send}><div class="grid2">
    <${Field} label="Who is away" hint=${staff.length ? "You can also do this for your direct staff" : null}><select value=${d.delegator_id} onChange=${f("delegator_id")}>${[me, ...staff].map((p) => html`<option value=${p.person_id}>${p.name}</option>`)}</select></${Field}>
    <${Field} label="For"><select value=${task} onChange=${f("task")}>${away.roles.APPROVER && html`<option value="APPROVAL">Approvals</option>`}<option value="RECEIPT">Receipts</option></select></${Field}>
    <${Field} label="Substitute" hint=${task === "APPROVAL" ? "Only persons with the approver role" : `Somebody from ${away.ent_code} who does not approve these purchases`}><select required value=${pick} onChange=${f("delegate_id")}><option value="">Please choose</option>${can.map((p) => html`<option value=${p.person_id}>${p.name}, ${p.title}</option>`)}</select></${Field}>
    <${Field} label="First day"><input type="date" required min=${today} value=${d.valid_from} onInput=${f("valid_from")} /></${Field}><${Field} label="Last day"><input type="date" required min=${d.valid_from} value=${d.valid_to} onInput=${f("valid_to")} /></${Field}></div>
    <div><button class="btn main" disabled=${busy}>Ask the substitute</button></div></form>`;
}
