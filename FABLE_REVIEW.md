# FABLE_REVIEW

Blank-slate review of the repository `syrom/P2P-concept`, state of `main` at commit `99d1855` (26 December 2026).
Nothing in the repository was changed except this file.

## How to read this file

| Mark | Meaning |
| --- | --- |
| **A** | Wrong result, broken control or a statement that is not true. Fix first |
| **B** | Gap, inconsistency or missing detail that weakens the concept |
| **C** | Small oddity, wording, housekeeping |
| *confirmed* | Checked by reading the code and by running it |
| *read* | Seen in code or text, not run |
| *to verify* | A suspicion from reading or from general knowledge. Needs a source or a test before anyone acts on it |

### What was reviewed, and how deeply

| Part | Depth |
| --- | --- |
| `README.md`, `AGENTS.md`, `docs/01`, `02`, `05`, `06`, `07`, `08`, `10`, `docs/parts/processes-intro.md`, generated `docs/04` | Read in full |
| `db/core.sql`, `db/postgres_hardening.sql` | Read in full |
| `prototype/app/engine.py`, `buying.py`, `main.py`, `tax.py`, `db.py`, `hrtb.py`, `flow.py`, `ai.py`, `errors.py` | Read in full |
| `prototype/app/contracts.py`, `seed.py` | Read in large part |
| `.github/workflows/tests.yml`, `Dockerfile`, compose files, requirements, `pom.xml`, `purchase_channel.dmn` | Read in full |
| `prototype/app/substitutes.py`, `paper.py`, `pdfread.py`, `pagewriter.py`, `einvoice.py`, `flowable.py`, `bpmn.py`, `scenarios.py` | Only searched for specific points. **Not reviewed line by line** |
| `prototype/static/*` (JavaScript, CSS, `fr.json`), all test files, `tools/*`, `processes/build_processes.py`, generated `docs/03` and `docs/09`, the SVG diagrams | Only searched for specific points. **Not reviewed line by line** |

The full test suites were not run again in this review. Two experiments were run against an in-memory copy of the prototype (findings P-01 and P-09). Version numbers of outside products (Flowable 8.0.0, PostgreSQL 19, CloudNativePG 1.31, Keycloak 26.8 and others) and the legal sources were **not** re-checked on the web. A second wave should finish the parts marked as not reviewed.

## The whole in one picture

| Area | A | B | C | Main message |
| --- | --- | --- | --- | --- |
| Posting and tax | 3 | 7 | 1 | An accepted tax difference deducts tax that was never charged. Account rules are hard-coded |
| Interfaces PSFT and KYRIBA | 2 | 5 | 0 | The payload does not carry what `docs/06` promises. No error path, no voucher number |
| Event log and evidence | 2 | 4 | 1 | Seals are written but never checked. The target function lets a writer choose the actor |
| Approvals, budget, orders | 0 | 9 | 1 | No withdraw, change, close or escalation. One cost centre per requisition |
| Data model | 1 | 8 | 2 | `invoice_reading` is missing from the data model document. Several states have no CHECK |
| Documents | 3 | 20 | 7 | Several places still say "please confirm" or "assumed" for decided points. Test counts are stale |
| Prototype API and security | 0 | 6 | 2 | Demo-only endpoints are not separated. Reading rules differ between pages and invoices |
| Tests and CI | 1 | 5 | 1 | One control is listed as "Automated test" but has no test |
| Repository | 0 | 2 | 4 | No licence file in a public repository |

Positive points, so that they are not lost in a second wave: one source for diagrams, BPMN and step tables; money in `Decimal` throughout the rules; the hash chain is the same in Python and SQL; row rules exist for every document table; the front end builds the page without `innerHTML` (one use, for its own SVG file); known limits are stated openly in `docs/10`.

---

## 1. Posting and tax

**P-01 (A, confirmed). An accepted tax difference books tax that was never charged, and hides the rest as "Rounding".**
`engine.py`, `book()`. The posting always uses the tax from the rule table, not the tax on the invoice. The difference to the gross amount goes to account 658000 with the text "Rounding", without any limit.
Experiment: scenario S01, invoice with 10 % instead of 20 % tax, accountant accepts the `TAX_MISMATCH`. Result: net 1,180.00, recoverable tax **236.00** booked although the supplier charged **118.00**, and **118.00 credited to 658000 "Rounding"**. The entity would deduct input tax it never paid.
Action: after an accepted difference, deduct at most the tax shown on the invoice. Limit the rounding line to the one-cent rule (decision 14) and refuse to post otherwise. Add a test.

**P-02 (A, read). The same mechanism hides every other difference.** Any gap between the supplier's gross amount and the calculated lines ends in 658000. The one-cent rule from decision 14 is checked at intake, but `book()` itself has no limit. Action: one assertion in `book()`.

**P-03 (A, read). Account determination is program code, not data.** Group accounts 401000, 404000, 409100, 445200, 445620, 445660, 447100, 467000, 486000, 606300 and 658000 are written into `engine.py` and `buying.py`. `tax_local()` contains a special case for `DE01` with local accounts 1571, 1576 and 1577. This contradicts the design rule that rules change without a release, and it will not survive 35 entities. Action: a table for posting rules (purpose, payment type, tax mechanism, rate → group account) and use the existing `local_acct` mapping for the local side.

**P-04 (B, read). Tax is calculated per line and compared with a fixed EUR 0.05.** `tax.compute()` rounds per line. EN 16931 calculates tax per rate on the sum of the lines, so long invoices can differ by more than five cents and stop without reason. The 0.05 is hard-coded in two places and not in `policy`. Action: compare per rate on summed bases; move the tolerance to `policy`.

**P-05 (B, read). The tax date is always the invoice date.** `step_determine_tax` uses `issue_date`. Delivery date or service period can decide on the rate when a rate changes. Action: store the tax point on the invoice and use it.

**P-06 (B, read). Currency conversion ignores the date.** `eur()` takes the newest row of `fx_rate` for every purpose, also for an invoice dated earlier. `posting_line` holds only the document currency; no functional-currency amount and no rate are stored or sent. Action: rate by document date; decide and document that PSFT converts, or store rate and converted amount.

**P-07 (B, read). Tax rules cannot express several real cases.** (a) `origin` knows only DOMESTIC, EU, NON_EU, which has no meaning for a Canadian or US entity. (b) Canada: place of supply between provinces and HST cannot be expressed; a Québec entity gets GST plus QST for every Canadian supplier. (c) USA: the rate depends on the ship-to place, but neither requisition nor order has a delivery address; the entity's state is used. (d) `ent.tax_regime` is filled and never read. (e) `tax.EU` uses two-letter codes, while decision 5 in the roadmap lists countries as `GER`, `RUM`, `BUL`, `VIE`, `MAR`, which are not ISO codes. (f) Greece uses the prefix `EL` in VAT IDs. Action: redesign `tax_rule` keys before issue 11 loads all countries.

**P-08 (B, to verify). French input VAT on services.** The prototype books recoverable VAT when the invoice is posted. For services in France the right to deduct generally follows the supplier's tax point, which is often the payment. If that applies to COMP's suppliers, the deduction would be too early. No source was checked in this review. Action: ask tax; if confirmed, add a mechanism "deductible on payment" fed by the payment status from PSFT.

**P-09 (B, confirmed). The person at the top of the reporting line cannot buy anything.** A requisition by the top manager ends with "Nobody stands above the requester. This purchase needs a decision outside the system". Action: decide the rule (for example board member or a named second person) and document it in `docs/04`.

**P-10 (B, read). Prepaid expenses without a contract are spread over twelve months from the invoice date** (`defer()`), whatever the service period is. Action: take the period from the invoice (`period` exists in the read document) or ask the accountant.

**P-11 (C, read). Asset start date is the invoice date,** not the receipt date. Credit notes for assets create no asset correction.

## 2. Interfaces: PSFT and KYRIBA

**I-01 (A, read). The PSFT business unit is never sent.** `step_send_psft` writes `BUSINESS_UNIT=ent`, the entity code. The column `ent.psft_business_unit` exists for this purpose and is filled by the seed with the same value, so no test can notice. Action: send `psft_business_unit`, and give at least one demo entity a different value.

**I-02 (A, read). The payload does not match `docs/06`.** The document promises `VCHR_PYMNT_STG` (due date, method, amount, hold), the direct-debit mandate, the prepaid release schedule and finished tax amounts per line. The payload contains header, lines and distributions only. Due date and method sit in the header; mandate, deferral schedule and tax codes or amounts per line are missing. Action: either extend the payload or correct the document; this is the core of issue 3.

**I-03 (B, read). No error path to PSFT.** `outbox()` writes every message directly as `CONFIRMED`. The state diagram in `docs/06` (QUEUED, SENT, CONFIRMED, FAILED) is not built, not in the BPMN and not in a test case. The log entry "Voucher confirmed by PSFT" is written although nothing confirmed. Action: simulate send, confirm and reject; add a scenario "PSFT refuses the voucher"; rename the log entry until then.

**I-04 (B, read). No place for the PSFT voucher number or the payment status.** `docs/07` says one number connects the purchase up to the voucher, and `docs/06` lists voucher number and payment status as inbound. No column holds them. The trigger `freeze_closed_invoice` would also refuse to write them on a posted invoice. Action: a table of its own for PSFT feedback.

**I-05 (B, read). Amounts leave as floating-point numbers.** `jdump()` turns `Decimal` into `float` for payloads and log details. `AGENTS.md` asks for `Decimal` for money. Action: write amounts as strings.

**I-06 (B, read). The daily comparison P2P against PSFT** (posted invoices without voucher, vouchers without invoice) is described in `docs/06` but not present. Not in the known limits.

**I-07 (B, read). KYRIBA.** `docs/06` says orders and contract instalments should feed the forecast if PSFT already sends vouchers. The prototype sends posted invoices only. The decision is still open and is not in the list of decisions.

## 3. Event log and evidence

**E-01 (A, read). Seals are never checked.** `step_anchor` stores a Merkle root per closed day. Nothing ever recalculates a root and compares it with `ledger_anchor`, neither in Python nor in SQL. `docs/08` claims that a recalculated chain "fits again, but not the timestamped seal". Today nobody would notice. Action: add the comparison to `verify_chain()` and to a PostgreSQL function, with a test that rewrites the whole chain.

**E-02 (A, read). In the target database a writer can choose the actor.** `append_event(p_actor, …)` is granted to `p2p_app` and accepts any actor. A compromised or faulty application session can write entries under another person's pseudonym. Action: derive the actor inside the function from `p2p_my_log_id()`; allow free actors only for `p2p_worker`.

**E-03 (B, read). The pseudonym protects less than the text suggests.** `person.log_id` is readable by every application user in PostgreSQL (`GRANT SELECT ON ALL TABLES … TO p2p_app`, and `person` has no row or column rule). `/api/meta` delivers `log_id` of all persons to every browser. Action: remove it from the API, add a column rule, and say in `docs/07` who may resolve a pseudonym.

**E-04 (B, read). "Daily" and "hourly" disagree.** `docs/01`, `docs/07` and `docs/08` describe a daily seal; issue 9 and one table row in `docs/08` ask for an hourly one. The prototype seals closed days only, so today's entries are unprotected until the next day. Action: decide and align.

**E-05 (B, read). Closed documents are frozen less than stated.** Only `invoice` (header) is frozen after posting. `invoice_line`, `invoice_exception`, `requisition`, `purchase_order`, `po_line`, `contract` and `approval_step` can still be changed by `p2p_app` within the row rules, for example a contract maximum. `docs/07` says "closed documents frozen". Action: freeze lines with their header, and orders after sending; or narrow the statement.

**E-06 (B, read). The four-eyes trigger for typed values has gaps.** `check_sod` on `invoice` runs only on UPDATE, and joins by file fingerprint instead of `invoice_reading.invoice_id`. An invoice inserted with `posted_by` already set passes. The rule "approver or receiver cannot release the invoice" exists in the application only, as `docs/04` says; consider a trigger for it as well.

**E-07 (C, read). System texts are treated as typed texts.** `denied()` passes its reason under the key `reason`, so program messages are stored in `event_text` and deleted after ten years.

## 4. Approvals, budget, orders, contracts

**F-01 (B, read). A requisition cannot be withdrawn, changed or sent back for rework.** A rejection is final. Not listed in the known limits or issue 30.

**F-02 (B, read). An order cannot be changed, cancelled or closed.** After a partial delivery the rest of the commitment stays on the budget for ever. No tolerance for over-delivery.

**F-03 (B, read). No deadlines.** The BPMN files have one timer (next instalment). There is no reminder, escalation or expiry for approvals, receipts, exceptions or pages waiting for an accountant. French payment terms carry fines, so waiting time matters.

**F-04 (B, read). One department and one project per requisition.** Coding sits on the header. A purchase cannot be split between cost centres or projects, per line or by percentage.

**F-05 (B, read). The group controller is a constant in the program** (`CONTROLLER` in `substitutes.py`), one person for all entities. Action: a role or a column per budget.

**F-06 (B, read). Budget.** `UNIQUE (dimension, code, fiscal_year)` has no entity, yet a budget row carries one `ent_code`; a project across entities therefore has one budget in one entity. The budget year is the year of the demo clock at submission, not the year of delivery. A requisition by department with a PROJ_CODE is checked against the department budget only.

**F-07 (B, read). Receipt only by the requester or a named substitute.** No central goods receipt, no warehouse role. For contracts nobody confirms the service at all, also not for use-based ones such as telephony. State this as a decision or change it.

**F-08 (B, read). Contracts.** The instalment plan always starts on the first day of a month; another start day is silently moved. No renewal by silence, no termination process, no storage of the signed contract. A fixed contract has no check against its maximum (2 % per instalment can add up).

**F-09 (B, read). Splitting control looks only at one requester with one supplier.** Splitting across colleagues or across suppliers of one group is not seen. The control lists catalogue orders too in the approval-level variant.

**F-10 (C, read). Offer comparison** divides by `delivery_days`; zero days or a missing quality score raise a program error.

## 5. Data model

**D-01 (A, confirmed). `invoice_reading` is missing from `docs/03-data-model.md`.** In `db/core.sql` the marker `-- @table invoice_line | …` stands in front of `CREATE TABLE invoice_reading`, and `invoice_reading` has no marker of its own. The generated document has no section and no diagram entry for the table that carries the second-accountant control.

**D-02 (B, read). Many state columns have no CHECK:** `requisition.status`, `purchase_order.status`, `invoice.status`, `contract.status`, `contract_schedule.status`, `rfq.status`, `catalogue_change.status`, `invoice_exception.status` and `owner_role`, `control_alert.status`, `outbound_message.status`, `ai_suggestion.outcome`, `invoice.payment_type`, `invoice.intake_channel`. `requisition.payment_type` has one, the others not.

**D-03 (B, read). Supplier.** One bank account per supplier in a column called `iban`; US and Canadian accounts are not IBANs. Lookup of an incoming invoice is by `tax_id` only, which is optional and not unique; a supplier without tax ID cannot send an invoice. No link supplier to entity.

**D-04 (B, read). Missing fields a reader expects:** delivery address and wanted date on requisition and order; tax point and exchange rate on the invoice; e-mail and language on `person`; attachments (offers, delivery notes, contracts); a parent for `dptmt`.

**D-05 (B, read). `requisition.dptmt_code` is mandatory also for project purchases;** `person.dptmt_code` has no foreign key.

**D-06 (B, read). `invoice.source_file BYTEA NOT NULL`** keeps originals in the database, while `docs/05` puts them into object storage under lock. State the target.

**D-07 (B, read). `tax_rule`** has no uniqueness rule. A general and a state-specific row for the same component would both match and break the key of `invoice_tax`.

**D-08 (B, read). `ledger_anchor`** is append-only with `timestamp_token` empty. A token that arrives later can never be stored. Relevant for issue 9.

**D-09 (B, read). `approval_level.valid_from`, `fx_rate.rate_date`, `tax_rule.valid_from`** are seeded with one start date. No test uses two validity periods, so the "dated rules" claim is untested.

**D-10 (C, read). `invoice_line.tax_charged_rate`** holds one rate; for Québec it is the sum of GST and QST.

**D-11 (C, read). Naming:** Singapore GST is stored as component `VAT`; `delegation` in the model, "substitute" everywhere else.

## 6. Documents

### `docs/01-concept.md`
- **DOC-01 (B).** The decision rows "Blockchain" and "Added scope: receipts, tolerances, approval levels, substitutes" still say "Concept, please confirm". COMP decided both (roadmap, decisions 4, 8, 11).
- **DOC-02 (B).** The table "Still assumed" still lists the four contract rules (approval on the maximum, 50 %, 10 %, accountants record index values). Roadmap decision 7 calls them decided and built.
- **DOC-03 (B).** "What the system covers", "Values" and "Prototype and target" do not mention invoices without embedded data, the second-accountant rule or the one-cent rule (decisions 13 and 14).
- **DOC-04 (B).** Works councils: only Germany (§ 87 BetrVG) is named. For a French listed company the consultation of the CSE and, for Québec, the provincial privacy law are missing. Same in `docs/07`, section Data protection. *To verify* with legal, with official sources.

### `docs/02-framework-evaluation.md`
- **DOC-05 (C).** The weighted scores were recalculated and are correct (4.40, 3.85, 3.05).
- **DOC-06 (B).** Several facts rest on secondary sources: Flowable licence and limits from a consultancy blog, Odoo from a vendor comparison site, ERPNext scale from a partner page; the author of the OCR benchmark has a commercial interest. Replace by primary sources (licence files, vendor documentation).
- **DOC-07 (B).** No evaluation of the database (alternatives to PostgreSQL), the front end, or a language or vision model against Tesseract with fixed rules.
- **DOC-08 (A).** The text-recognition figures cannot be reproduced. The scripts that produced them were never committed, and the sample set is not named file by file. `docs/02` speaks of 8 samples, the roadmap of 31. Commit the scripts and the list of samples, or mark the figures as a one-off measurement.

### `docs/05-technical-specification.md`
- **DOC-09 (A).** "Tests done so far" is stale: Flowable engine "14 of 14" and PostgreSQL "21 of 21". The last recorded runs were 15 and 24. Better: no numbers in prose, or generate them.
- **DOC-10 (B).** The list of database triggers for segregation of duties omits the invoice trigger for typed values.
- **DOC-11 (B).** The state diagram lacks contract, page (`invoice_reading`) and the missing states from F-01 and F-02.
- **DOC-12 (B).** Sizing ignores text recognition (seconds of CPU per page) and names the serial write to the log as a bottleneck without a measured limit. Availability 99.5 %, RPO and RTO are proposals; say so in the decision list.
- **DOC-13 (B).** The API table omits `/api/meta`, `/api/txns`, `/api/catalogues/{cat}/items`, `/api/controls/run`, `/api/controls/alerts/{id}`, `/api/scenarios…`, `/api/process/{id}.svg`, `/health` and the demo-only endpoints. Virus scan, idempotency keys and versioned paths are target only; mark them.
- **DOC-14 (C).** Product versions were not re-checked in this review.

### `docs/06-integrations.md`
- **DOC-15 (A, same as I-02).** Staging-table list and payment-type table promise more than the payload contains.
- **DOC-16 (B).** "The buyer's VAT ID must belong to the ENT that ordered." The code compares only when the invoice carries a buyer tax ID; an invoice without one passes.
- **DOC-17 (B).** HRTB rules "open steps go to the new manager", "import stops at a loop or more than 5 % changes" are not in the prototype (`hrtb.py` checks pseudonyms only) and not in the known limits.
- **DOC-18 (C).** "Card provider, daily file" and "Rates from PSFT" have no further description.

### `docs/07-compliance.md`
- **DOC-19 (B).** "The due date is calculated on receipt." The code adds the term to the invoice date. The French rule of 45 days end of month is described but cannot be calculated.
- **DOC-20 (B).** The country list of decision 5 has 20 countries. Rules exist for France, EU in general, Germany, Belgium, Canada, USA. The United Kingdom, Ukraine, Japan, Australia, China, Morocco, Vietnam, Singapore, India, Brazil, Sweden, Romania, Bulgaria, Spain, Italy and Poland have no row, and roadmap step 4 calls GBR and UKR "EU ENTs" by position. Several of these countries have their own e-invoicing or clearance duties. *To verify* country by country in issue 11.
- **DOC-21 (B).** Some sources are not official (a private observatory for the number of platforms, a tax office info page, a blog). `AGENTS.md` asks for official sources for legal statements.
- **DOC-22 (B).** Retention: "10 years" for everything, but Canada (six years, copy in Canada) and the deletion duty after the period are only pointed to issues. A table per country and document type is missing.
- **DOC-23 (C).** The demo case for Texas uses 8.25 % as one rate for the state; the text itself says "up to".

### `docs/08-ai-and-event-log.md`
- **DOC-24 (B).** Rule 4 says input and decision are stored in `ai_suggestion`. The outcome `DISCARDED` is never written; inputs are never deleted although `docs/07` proposes one year. Rule 6 (test set and minimum hit rate) has no counterpart in the repository.
- **DOC-25 (B).** See E-01 and E-04.

### `docs/10-roadmap.md`
- **DOC-26 (B).** Step 1 "All 35 test cases run on the target platform": the prototype rules run on DuckDB. Nothing in the roadmap says who ports the Python rules to PostgreSQL and when; `core.sql` plus hardening is tested with its own 24 tests, not with the 35 cases.
- **DOC-27 (B).** The known limits omit: P-09, F-01 to F-04, I-03, I-04, I-06, E-01, the missing HRTB checks, no e-mail or notification at all (only substitutes are named), no supplier portal, no reporting or export for auditors.
- **DOC-28 (C).** Country codes are not ISO 3166 (GER, RUM, BUL, VIE, MAR).

### `README.md`, `AGENTS.md`
- **DOC-29 (C).** First line of the README is informal ("Established thru Perplexity Computer").
- **DOC-30 (C).** `AGENTS.md` does not say that test counts in prose must be updated, which is how DOC-09 arose.

## 7. Prototype: API and security

**S-01 (B, read). Demo-only functions are mixed with real ones.** `/api/reset`, `/api/txns/{txn}/advance`, `/api/scenarios/{code}/start`, `/api/controls/tamper` and the supplier-side actions `invoice`, `rfq_bids`, `duplicate`, `settlement` in `/do` need no role. `tamper` rewrites the event log. Action: one switch (for example `P2P_DEMO=1`) that removes them, and a test that they are gone without it.

**S-02 (B, read). Reading rules are inconsistent.** A page without embedded data is shown only to accountants of the entity and to supervision. The original of every other invoice (`/api/invoices/{inv}/original`), with the same bank data, needs no person at all. Importing an invoice needs no accountant role.

**S-03 (B, read). The language model is called while the database is locked.** `/api/ai/intake` runs inside `unit()`. A slow endpoint (timeout 30 s) stops every other user. The catalogue and category names of the entity are sent to that endpoint; say so in `docs/08`.

**S-04 (B, read). No protection against repeated requests.** A double click on submit creates two requisitions. Idempotency keys are target only.

**S-05 (B, read). Defaults.** Flowable admin password `test`, database password `flowable`, CORS open for every origin. Acceptable for a demo; the compose file should refuse to start outside localhost or say so loudly.

**S-06 (B, read). The DOCTYPE check is a text search** on the decoded XML. Python's `ElementTree` does not resolve external entities, so the risk is low, but a hardened parser (for example `defusedxml`) would make the rule independent of the search.

**S-07 (C, read).** `/api/process/{pid}.svg` builds the path before it checks the name. The check follows and no file outside is read; reorder for clarity.

**S-08 (C, read).** The image runs one worker by design (DuckDB, one lock). Say so in the README, otherwise somebody adds `--workers`.

## 8. Tests and CI

**T-01 (A, confirmed). A control is listed as tested and is not.** `docs/04`, table Controls: "Tax charged differs from the tax rule | Shown by: Automated test". No test and no scenario sends a wrong tax amount (`tax_rate` and `TAX_MISMATCH` appear in no test file). P-01 could not have survived a test.

**T-02 (B).** No test for: two validity periods of a rule (D-09), currency rate by date, a refused PSFT voucher, a rewritten chain against its seal, a requisition by the top manager, partial input-tax deduction (`recoverable_pct` below 100), non-EU and Canadian cross-province cases.

**T-03 (B).** The CI has no static checks: no linter, no type check, no dependency audit, no secret scan, no coverage figure. Base images and GitHub actions are pinned by tag, not by digest.

**T-04 (B).** Generated files: `tests/test_docs.py` runs `tools/build_docs.py --check`, so `docs/03`, `04` and `09` are covered. *To verify* that the BPMN files and the process diagrams from `processes/build_processes.py` are compared with a fresh build as well.

**T-05 (B).** French: `test_french.py` is small. *To verify* that it fails for a missing key in `fr.json` and for English text built in Python messages.

**T-06 (B).** Text-recognition tests use only pages the prototype made itself (stated in the limits). The public sample set of the measurement is not in the repository (see DOC-08).

**T-07 (C).** The five skipped prototype tests are the Flowable server tests (no `FLOWABLE_TEST_URL`). Say so in `docs/09`, so that a local "all green" is not read as complete.

## 9. Repository

- **R-01 (B).** No `LICENSE` file although the repository is public. Without one, nobody else may use the content. Decide.
- **R-02 (B).** No `SECURITY.md`, no `CONTRIBUTING.md`, no issue or pull-request templates, no `CODEOWNERS`. *To verify:* branch protection on `main` (required checks, no direct push).
- **R-03 (C).** Very long source lines (up to about 400 characters) in `engine.py`, `seed.py`, `main.py` and `postgres_hardening.sql` make review hard. A formatter with a line limit would help the second reviewer that `docs/08` asks for.
- **R-04 (C).** The row rules in `postgres_hardening.sql` are built by text replacement inside a `DO` block. It works and is tested, but a reviewer cannot read the final policies. Generate a readable listing into `docs/03`.
- **R-05 (C).** `seed.py` holds the real INSEE index values; ILC 2025-Q4 (134.62 after 137.09) looks unusual. *To verify* against the INSEE page.
- **R-06 (C).** No changelog; the history is in pull requests only.

---

## Summary as an instruction prompt for a second wave

Copy the block below to start the second wave.

```text
You continue the project "P2P concept for COMP" in the repository https://github.com/syrom/P2P-concept (branch main).
Follow README.md and AGENTS.md. Work on feature branches, open pull requests, never push to main, never merge
without the owner's explicit approval. Keep documents and code in step. Track work in GitHub Issues.
If an important design choice is unclear, ask the owner and present the three best alternatives.
Read FABLE_REVIEW.md first. Its finding numbers are used below. Items marked "to verify" there need a source
or a test before you act.

Goal of this wave: make what exists correct and consistent. Do not add new scope unless a step below says so.

Step 0. Prepare
- Create one GitHub issue per package below (A to H) and link the finding numbers.
- Finish the review of the parts FABLE_REVIEW.md lists as not reviewed line by line (substitutes.py, paper.py,
  pdfread.py, pagewriter.py, einvoice.py, flowable.py, bpmn.py, scenarios.py, static files, tests, tools,
  build_processes.py). Add what you find to the issues.

Package A. Posting and tax (P-01 to P-07, P-10, T-01). Highest priority.
- An accepted tax difference must never deduct more tax than the invoice shows. Limit the rounding line in
  book() to the one-cent rule and refuse to post otherwise.
- Move account determination from code into data (posting-rule table). Remove the DE01 special case.
- Compare tax per rate on summed bases. Move the tolerance into policy. Use a tax point and a rate by date.
- Add tests: wrong tax accepted, wrong tax refused, long invoice with per-line rounding, partial deduction.
- Ask the owner before changing the keys of tax_rule (P-07). Present three alternatives.

Package B. PSFT and KYRIBA (I-01 to I-07).
- Send psft_business_unit. Bring payload and docs/06 into agreement, including payment data, mandate,
  prepaid schedule and tax per line. Write amounts as strings, not floats.
- Build the message states QUEUED, SENT, CONFIRMED, FAILED with a simulated PSFT answer, a store for voucher
  number and payment status, the daily comparison, and one new test case "PSFT refuses the voucher".

Package C. Event log (E-01 to E-07).
- Check seals: recalculate each sealed day and compare, in Python and in PostgreSQL. Test with a rewritten chain.
- In PostgreSQL derive the actor inside append_event for application sessions.
- Hide log_id from the API and from ordinary database users. Decide daily or hourly sealing with the owner
  and align docs/01, 07, 08 and issue 9.
- Freeze lines and orders as the documents claim, or narrow the claim.

Package D. Process gaps (F-01 to F-10, P-09). Ask the owner first which of these belong to the concept:
withdraw and change a requisition, change and close an order, reminders and escalation, split coding per line,
controller as a role, budget year and budget per entity, central goods receipt, service confirmation for
contracts, contract renewal and termination, rule for the top manager.
Present them as one table with a recommendation each. Build only what is approved.

Package E. Data model (D-01 to D-11).
- Fix the @table marker so that invoice_reading appears in docs/03. Add CHECKs for all state columns.
- Propose changes for supplier bank data, supplier lookup, delivery address, attachments, validity tests.

Package F. Documents (DOC-01 to DOC-30).
- Remove every "please confirm" and "assumed" for decided points. Add the decisions 13 and 14 to docs/01.
- Replace stale test counts by generated numbers or remove them. Complete the API table and the state diagram.
- Commit the text-recognition measurement scripts and the list of samples, or mark the figures as one-off.
- Replace secondary sources by official ones. Add the missing known limits to docs/10. Use ISO country codes.
- Legal points marked "to verify" (CSE in France, Quebec privacy law, French input VAT on services,
  rules for the other countries of decision 5): research official sources, then propose text. Do not state
  a legal rule without an official source.

Package G. Prototype safety (S-01 to S-08).
- One switch for demo-only endpoints, with a test. Same reading rule for all invoice originals. Role check on
  import. Call the language model outside the database lock. Protection against repeated submits.

Package H. Tests, CI and repository (T-02 to T-07, R-01 to R-06).
- Add the missing tests named in T-02. Add linter, type check, dependency audit and a check that generated
  files are up to date. Ask the owner about a licence. Add SECURITY.md and templates.

Order: A, C, B, E, F, G, H, and D after the owner's answers. One pull request per package, each with tests and
updated documents. After each package, update docs/10-roadmap.md and close or update the issue.
Finish with a short report: what changed, what was verified and how, what stays open.
```
