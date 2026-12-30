# P2P system for COMP: concept

Version 1.0, 26 December 2026. Start here. The other documents give the details.

## The whole in one picture

![Technical setup](diagrams/architecture.svg)

One system covers everything from the need to the approved voucher. It keeps its own rules, approvals and evidence. PSFT stays the ledger and pays; KYRIBA plans the cash.

Every purchase is one numbered transaction. Requisition, approvals, order, receipt, invoice, tax, posting and hand-over share that number, so audit can follow a purchase in either direction.

## Decisions

| Question | Decision | Why | Decided by |
| --- | --- | --- | --- |
| Framework | Python service, PostgreSQL, Flowable for processes and rules | Processes stay readable for auditors, no licence cost, all data in one database | COMP, 26 Dec 2026 |
| Added scope | Budget and commitment check, sourcing events (RFQ) | Missing in the brief | COMP, 26 Dec 2026 |
| Added scope | Receipts, tolerances, approval levels, substitutes, currencies, accruals for goods received | Without them the invoice check does not work | COMP, 26 Dec 2026 |
| Not included | Supplier onboarding, intercompany purchases | Offered, not chosen. PSFT stays master for suppliers | COMP, 26 Dec 2026 |
| Blockchain | A hash-chained log in PostgreSQL plus an hourly qualified timestamp, no shared chain | Same proof of integrity without partners, tokens or a second system | COMP, 26 Dec 2026. The timestamp is not built yet |
| AI | Drafts and suggestions. Rules and people decide | Every result can be explained and repeated | Principle of the concept |
| Payment | Only voucher and forecast leave the system | Boundary set in the brief | COMP |

## What the system covers

| Area | Covered |
| --- | --- |
| Buying | Free-text request, catalogue, sourcing event, order, long-term contract |
| Contracts | Framework with maximum and catalogue, rent, insurance, leasing, energy and telephone by use, index clauses, notice dates |
| Goods and services | Direct expense, assets with class and useful life, services |
| Invoices | E-invoices, and PDFs, scans or photos without embedded data. An accountant confirms what the system read |
| Payment types | Standard invoice, recurring invoice, direct debit, card, one-off advance, prepaid annual service, credit note |
| Tax | EU VAT, reverse charge, import VAT, GST and QST, US sales and use tax, other VAT; one or more treatments per invoice line. The place of supply decides, so goods for Toronto carry HST and goods for Montréal GST and QST |
| Coding | DPTMT_CODE always, PROJ_CODE optional or mandatory per ENT, GROUP_ACCTS with one or more LOCAL_ACCTS |
| Approval | DPTMT_CODE along the HRTB hierarchy, PROJ_CODE with approvers chosen per requisition, also from other ENTs |
| Supervision | Automatic controls, findings, tamper check, full history per purchase |

## Documents

| No. | Document | For |
| --- | --- | --- |
| 02 | [Framework evaluation](02-framework-evaluation.md) | Decision makers, architects |
| 03 | [Data model](03-data-model.md) | Developers, data and audit |
| 04 | [Processes and roles](04-processes-and-roles.md) | All roles, audit |
| 05 | [Technical specification](05-technical-specification.md) | Developers, operations |
| 06 | [Integrations](06-integrations.md) | PSFT, KYRIBA and HRTB teams |
| 07 | [Compliance](07-compliance.md) | Legal, tax, internal audit |
| 08 | [AI and event log](08-ai-and-event-log.md) | Audit, data protection, developers |
| 09 | [Test cases](09-test-cases.md) | Testers |
| 10 | [Roadmap and open points](10-roadmap.md) | Project management |
| 11 | [Guide for evaluators](11-evaluation-guide.md) | Everybody who tries the prototype |
| 12 | [IT setup](12-it-setup.md): cloud and on premises | Decision makers, IT operations, security |
| 13 | [Business case](13-business-case.md): build and running costs of both | Decision makers, finance |
| 14 | [Business case: buying](14-business-case-buy-alternative.md): own software compared with Ivalua, Zycus, Zip and Basware | Decision makers, finance |
| | [Audit and approval](AUDIT_and_APPROVAL.md): approval by PROJ_CODE, proof and protection of the records, also in plain words | Decision makers, internal audit |

## Prototype and target

The prototype shows the functions. It is not the production system.

| Topic | Prototype | Target |
| --- | --- | --- |
| Database | DuckDB, one file or memory | PostgreSQL cluster. The same SQL model is already tested there |
| Processes | Python follows the BPMN files itself. With a setting, a Flowable server runs them | Flowable server. All test cases already give the same result there |
| Sign-in | Choose a person from a list | Single sign-on |
| Reading rights | Everyone sees everything | Own purchases, own ENT, supervision sees all |
| PSFT, KYRIBA, suppliers | Simulated, messages can be viewed | Real interfaces |
| AI intake | Simple rules, labelled as such; a model can be connected | Model behind a gateway, with tests |
| Event log | Hash chain, hourly seal and check of both, without timestamp | Append-only database rights, qualified timestamp |

## Values

Decided by COMP on 26 December 2026:

| Item | Value |
| --- | --- |
| Approval by the direct manager | Every purchase |
| Approval by level 2 in addition | Above EUR 25,000 net |
| Approval by level 3 in addition | Above EUR 100,000 net |
| Substitute who is also the next manager | A second person decides |
| Longest period for one substitute | 60 days |
| Purchases approved by a substitute that supervision reviews | Above EUR 25,000 net |
| Sourcing event required from | EUR 50,000 net |
| Price tolerance | 2 % and EUR 50 per line |
| Automatic posting of clean invoices up to | EUR 2,000 gross |
| Approval of a long-term contract by use or with an index | On the maximum value, not on the expected value |
| Contract by use: largest difference that may be agreed | 50 % of the expected amount |
| Contract with an index: largest yearly increase an approval may cover | 10 % |
| Who records index values | Accountants, because purchasers own the contracts |
| Supplier, bank account, currency, an amount, the document type, the order or the contract number changed on a page the system read | A second accountant releases the invoice |
| Net plus tax differs from the stated total | One cent is booked as rounding. A larger difference goes back to the supplier |

Still assumed:

| Item | Assumed |
| --- | --- |
| Asset only from a unit price of | EUR 500 |
| Catalogue price increase accepted automatically up to | 3 % |
| Tax on the invoice may differ from the tax by rule up to | EUR 0.05 per rate |
| Volume for sizing | 120,000 requisitions and 250,000 invoices per year |

COMP is an invented company. People, budgets, accounts and tax IDs in the demo are invented too. Only the index values are real, published by INSEE.

## The three points that need attention first

1. **E-invoicing platform.** Large French companies had to be able to receive and issue e-invoices from 1 September 2026, through an approved platform ([service-public.gouv.fr](https://entreprendre.service-public.gouv.fr/actualites/A18953)). A self-built P2P system does not replace that platform. COMP has chosen GENERIX. Its interface has to be connected. The [tax administration](https://www.impots.gouv.fr/je-consulte-la-liste-des-plateformes-agreees) lists it as registered, with the audit report still to come (as of 27 December 2026). Check this again before the pilot.
2. **PSFT interface.** The hand-over uses the PSFT voucher staging tables ([Oracle](https://docs.oracle.com/cd/F46511_01/fscm92pbr41/eng/fscm/fapy/UnderstandingVoucherBuildProcessing-9f7138.html)). A test load in COMP's own PSFT must confirm fields and business units early.
3. **Works councils and data protection.** The log records what each employee does. In Germany, technical systems suited to monitoring employees need works council agreement ([§ 87 BetrVG](https://www.gesetze-im-internet.de/betrvg/__87.html)). In France, the CSE is consulted before the decision ([Code du travail, L2312-38](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000035610275/)). Québec requires a privacy impact assessment ([Act P-39.1](https://www.legisquebec.gouv.qc.ca/en/document/cs/P-39.1)). See [Compliance](07-compliance.md#data-protection).
