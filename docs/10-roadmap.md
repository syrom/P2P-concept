# Roadmap and open points

## Steps

The order matters more than dates. A schedule needs the team size and PSFT's release calendar, which are not known yet.

| Step | Content | Finished when |
| --- | --- | --- |
| 0. Decide | Open points below, e-invoicing platform, test load into PSFT, comparison with PeopleSoft eProcurement and with [SaaS providers](14-business-case-buy-alternative.md) | One voucher of each payment type is in the PSFT test system. Decision to build confirmed |
| 1. Foundation | PostgreSQL, Flowable, sign-in, rights, interfaces HRTB and PSFT, automated builds | All test cases run on the target platform, with the Python rules on PostgreSQL instead of DuckDB |
| 2. Pilot | MOTHER, one department, catalogue and one-off purchases, standard payment | One full month closed. Internal audit has checked the evidence |
| 3. Full scope in France | Long-term contracts, sourcing, advances, direct debit, card, assets | All payment types in live use |
| 4. ENTs in the EU | Country by country, with tax rules, accounts, languages, works councils | Country checklist signed by tax and legal |
| 5. Canada and USA | Storage in Canada, French names in the master data, state taxes, PDF invoices | As step 4 |
| 6. Rest of the world | One by one, with GBR and UKR, which are not in the EU | As step 4 |

**Who moves the rules to PostgreSQL.** The business rules in Python run on DuckDB today. Only the data model and the database rules have been tested on PostgreSQL. The development team replaces the database access (`prototype/app/db.py`) in step 1 and lets all test cases run there. This is the largest technical task of step 1. The [business case](13-business-case.md#software) plans 180 days for it, a judgement and not an offer.

The AI functions beyond intake start after step 2. They need real data for testing.

## Decisions by COMP

Answered on 26 December 2026.

| No. | Question | Decision |
| --- | --- | --- |
| 1 | Approved e-invoicing platform? | GENERIX. Its interface has to be connected ([issue 2](https://github.com/syrom/P2P-concept/issues/2)) |
| 2 | Who reserves budgets? | Only the P2P system. PSFT receives results |
| 3 | Main account in PSFT? | The local account |
| 4 | Thresholds and approval limits? | Direct manager for every purchase, level 2 in addition above EUR 25,000, level 3 in addition above EUR 100,000. Sourcing event from EUR 50,000, tolerance 2 % and EUR 50 per line, automatic posting up to EUR 2,000 |
| 5 | Which countries? | FRA, GBR, SWE, DEU, ROU, BGR, ESP, ITA, UKR, POL, JPN, AUS, CHN, USA, CAN, MAR, VNM, SGP, IND, BRA (codes of ISO 3166). Smaller ENTs receive 2,000 to 5,000 invoices per year, a few large ones 25,000 to 30,000, mainly in FRA and CAN. Planning value for the group: 250,000 per year, an estimate |
| 6 | Canada: store abroad or a copy? | Copy in Canada |
| 7 | Energy, telephone and similar? | Long-term contracts with a variable amount. Built, together with index clauses. The approval level follows the contract maximum. The agreed difference is at most 50 %, a yearly index increase at most 10 %. Accountants record index values, nobody can change them afterwards |
| 8 | Who confirms receipt when the requester is absent? | A named substitute, never the approver. A process for delegating approvals is added. Both are built |
| 8a | Substitute who is also the next manager? | A second person decides, the next manager above |
| 8b | Rules for substitutes? | At most 60 days. The direct manager may name the substitute too. Same ENT for receipts. If nobody is above the substitute, the absent approver decides personally. Supervision gets a finding above EUR 25,000 |
| 9 | Supplier onboarding and changes to supplier data? | Outside the P2P system |
| 10 | Purchases between ENTs? | Stay in PSFT |
| 11 | Protection of the event log? | Hash chain with an outside timestamp. People appear in the log only under a pseudonym from HRTB, which is not random and never changes. COMP decided this on 26 December 2026, on the responsibility of the project owner. This is built |
| 12 | Securities registered in the USA? | None assumed |
| 13 | Accountant changes the supplier, bank account, currency or an amount read from a page? | Another accountant releases the invoice. Built |
| 14 | Net plus tax differs from the stated total? | One cent is allowed and booked as rounding. A larger difference goes back to the supplier. Built |
| 15 | Which key do tax rules have? | The place: country and region of supply, country and region of the supplier, goods or service. The most specific rule wins. A delivery address is mandatory. Built |
| 16 | How often is the log sealed? | Every hour, with a qualified timestamp every hour ([issue 34](https://github.com/syrom/P2P-concept/issues/34)) |
| 17 | Which process gaps are closed? | All recommended ones and split coding per line, see [issue 35](https://github.com/syrom/P2P-concept/issues/35). Central goods receipt is not built: the requester or a named substitute confirms |
| 18 | Licence of the repository? | All rights reserved ([issue 39](https://github.com/syrom/P2P-concept/issues/39)) |
| 19 | When does the system remind and escalate? | Reminder after 3 working days, information to the direct manager after 5. Decided on 27 December 2026 |
| 20 | May the project owner be the only approver with PROJ_CODE? | Yes, up to EUR 25,000, unless the owner is the requester. Then the manager above the owner decides. Decided on 27 December 2026, built |
| 21 | How does COMP evaluate the prototype? | Everybody runs an own copy on the own computer ([guide](11-evaluation-guide.md)). A server for many people is prepared only if COMP asks for it ([issue 52](https://github.com/syrom/P2P-concept/issues/52)) |
| 22 | When do the list of entities, the final tax rules and the PSFT test follow? | After the evaluation. The prototype shows how the functions work, its tax rules are examples |
| 23 | How many users, what peak, what availability? | 15,000 potential users: 4,000 managers and approvers, up to 400 in procurement, up to 400 in accounting. Up to 3,500 users in one hour. Availability above 97.5 %. Decided on 30 December 2026. This replaces 2,500 managers and above 99 % of the first brief |
| 24 | Cloud or on premises? | Open ([issue 54](https://github.com/syrom/P2P-concept/issues/54)). Both are specified in [IT setup](12-it-setup.md), costs in the [business case](13-business-case.md) |
| 25 | Own software or a SaaS provider? | Open ([issue 56](https://github.com/syrom/P2P-concept/issues/56)). Proposal: tender first, then decide. Costs in [buying from a SaaS provider](14-business-case-buy-alternative.md) |

## Second wave: corrections after the review

A second review (`FABLE_REVIEW.md`) found errors and gaps. They are corrected in eight packages, one pull request each:

| Package | Subject | Issue | State |
| --- | --- | --- | --- |
| A | Posting and tax | [32](https://github.com/syrom/P2P-concept/issues/32) | Done |
| B | PSFT and KYRIBA | [33](https://github.com/syrom/P2P-concept/issues/33) | Done |
| C | Event log | [34](https://github.com/syrom/P2P-concept/issues/34) | Done |
| D | Process gaps | [35](https://github.com/syrom/P2P-concept/issues/35) | Done. Central goods receipt is not built (decision 17) |
| E | Data model | [36](https://github.com/syrom/P2P-concept/issues/36) | Done. Larger changes are [proposals](03-data-model.md#proposed-changes) |
| F | Documents | [37](https://github.com/syrom/P2P-concept/issues/37) | Done |
| G | Prototype safety | [38](https://github.com/syrom/P2P-concept/issues/38) | Done |
| H | Tests, CI and repository | [39](https://github.com/syrom/P2P-concept/issues/39) | Done. The settings on GitHub below are a step of the owner |

### Settings on GitHub

Only the owner can switch these on (**Settings** of the repository). Nothing in the repository depends on them, but without them the rules are an agreement and not a lock.

| Setting | Why |
| --- | --- |
| Branch rule for `main`: pull request and green checks required, no direct or forced push | Today anybody with write access can push to `main` |
| Private vulnerability reporting | `SECURITY.md` points to it |
| Secret scanning with push protection | Refuses a secret before it is public. The check in CI finds it only afterwards |

## Waiting for COMP or a third party

These issues are open, in the recommended order:

| Issue | Subject | Needed from COMP |
| --- | --- | --- |
| [11](https://github.com/syrom/P2P-concept/issues/11) | Tax rules for all countries | After the evaluation: list of the 35 ENTs with country, and province or state for Canada and the USA |
| [3](https://github.com/syrom/P2P-concept/issues/3) | Test load into PSFT | After the evaluation: access to a PSFT test system |
| [3](https://github.com/syrom/P2P-concept/issues/3) | Cash forecast | Does PSFT already send open vouchers to KYRIBA? Then only orders and instalments come from the P2P system |
| [2](https://github.com/syrom/P2P-concept/issues/2) | Interface to GENERIX | Interface description and test access. On 27 December 2026 the official list still waited for its audit report |
| [18](https://github.com/syrom/P2P-concept/issues/18) | Single sign-on | Name of the sign-in system, and a test connection |
| [29](https://github.com/syrom/P2P-concept/issues/29) | Reading test with real invoices | At least 200 invoices from Canada and the USA, in a protected place |
| [9](https://github.com/syrom/P2P-concept/issues/9) | Outside timestamp for the log | Choice of a qualified provider |
| [26](https://github.com/syrom/P2P-concept/issues/26) | Deletion of personal data | Retention period per document type and country |
| [20](https://github.com/syrom/P2P-concept/issues/20) | Copy of records in Canada | Place and scope of the copy |
| [27](https://github.com/syrom/P2P-concept/issues/27) | French names and text review | One reviewer in France, one in Québec |
| [30](https://github.com/syrom/P2P-concept/issues/30) | Smaller functional gaps | Nothing, can start at any time |
| [19](https://github.com/syrom/P2P-concept/issues/19) | Load and security tests | The target platform must exist first |

## Known limits of the prototype

- No real sign-in. Everyone can read everything except original invoices and pages. The complete reading rights exist and are tested in the target database, PostgreSQL.
- PSFT, KYRIBA and the supplier side are simulated. The simulated PSFT checks business unit, sums and payment schedule, nothing more.
- A posted invoice cannot be reversed. If PSFT refuses a voucher because the posted data is wrong, the case needs a manual solution outside the prototype.
- E-invoices are checked for correct sums, not for every rule of the standard. PunchOut is missing.
- Reading of PDFs and scans was measured on 31 public sample invoices, mostly German. Canadian and US layouts were only tested on pages made by the prototype itself. Handwriting is not supported. It needs a test with real supplier invoices before the pilot ([issue 29](https://github.com/syrom/P2P-concept/issues/29)).
- An invoice line without a reference to the order line is not matched automatically. The purchaser decides.
- Contracts by use compare amounts, not meter readings or unit prices. All instalments of a contract have the same expected amount, also for heating in winter.
- Index clauses use one index with a yearly adjustment. Quarterly adjustment, minimum thresholds and mixed formulas are missing. Index values are typed in, not fetched.
- The French texts have not been reviewed by a native speaker yet. COMP has the check done outside the repository, the texts stay in use until then. Master data has no French names yet ([issue 27](https://github.com/syrom/P2P-concept/issues/27)).
- Typed texts of the log are deleted after ten full years, an assumption. Documents, findings and the history of Flowable need deletion runs of their own ([issue 26](https://github.com/syrom/P2P-concept/issues/26)).
- The seals have no outside timestamp yet. Somebody who can change the log and all seals would not be noticed ([issue 9](https://github.com/syrom/P2P-concept/issues/9)).
- The prototype runs on DuckDB. The frozen documents and the derived actor are database rules for PostgreSQL. They are tested there with the data of the prototype, not with the running prototype.
- In France, input VAT on services is deducted at posting. By law it is deductible on payment, unless the supplier opted for debits ([Compliance](07-compliance.md#france)).
- An invoice under reverse charge without the buyer's VAT ID is not refused.
- "45 days end of month" cannot be used as a payment term.
- The import from HRTB checks pseudonyms only. It does not move open approvals to a new manager and does not look for loops or unusually many changes.
- There is no e-mail or other message to anybody. Reminders and escalations only appear in **My work**. Public holidays count as working days.
- A sent order cannot be changed, only closed. A contract request can be withdrawn, but not sent back or changed, and its cost cannot be split.
- A termination inside a paid period creates no amount to claim back. The supplier has to send a credit note.
- The signed contract itself is not stored. Instalments always start on the first day of a month.
- Prepaid cost carries the account of the plan but no department.
- There is no supplier portal and no export for auditors. Auditors read the screens or the database.
- Inputs to the AI draft are never deleted.
- Budget is only committed for years that already have a budget.
- Tax rules cover the demo cases, not all countries and exceptions. In Canada only Québec, Ontario and Nova Scotia have rules. Elsewhere an accountant decides.
- Delivery outside the country of the entity leads to foreign tax. The prototype has no refund procedure for it. An accountant has to refuse the invoice or clear it by hand.
- A page without embedded data has one tax amount and one rate. It is split between GST and QST by rule, so an error in only one of them is not noticed.
- Every test case moves the demo clock on. After several rounds of all cases, budgets are used up and contracts end. A reset helps.
- All users of one copy share the data and the clock, and lists get slower with the number of purchases ([issue 52](https://github.com/syrom/P2P-concept/issues/52)).
- A return after full receipt is recorded, but has no process of its own yet.
- With Flowable, demo data is reset only by emptying both databases.
- Substitutions start and end with the daily control run or when somebody opens the purchase.

Smaller gaps are collected in [issue 30](https://github.com/syrom/P2P-concept/issues/30). The [GitHub issues](https://github.com/syrom/P2P-concept/issues) track the outstanding work.
