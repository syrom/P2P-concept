# Roadmap and open points

## Steps

The order matters more than dates. A schedule needs the team size and PSFT's release calendar, which are not known yet.

| Step | Content | Finished when |
| --- | --- | --- |
| 0. Decide | Open points below, e-invoicing platform, test load into PSFT, comparison with PeopleSoft eProcurement | One voucher of each payment type is in the PSFT test system. Decision to build confirmed |
| 1. Foundation | PostgreSQL, Flowable, sign-in, rights, interfaces HRTB and PSFT, automated builds | All 35 test cases run on the target platform |
| 2. Pilot | MOTHER, one department, catalogue and one-off purchases, standard payment | One full month closed. Internal audit has checked the evidence |
| 3. Full scope in France | Long-term contracts, sourcing, advances, direct debit, card, assets | All payment types in live use |
| 4. EU ENTs | Country by country, with tax rules, accounts, languages, works councils | Country checklist signed by tax and legal |
| 5. Canada and USA | Storage in Canada, French names in the master data, state taxes, PDF invoices | As step 4 |
| 6. Rest of the world | One by one | As step 4 |

The AI functions beyond intake start after step 2. They need real data for testing.

## Decisions by COMP

Answered on 26 December 2026.

| No. | Question | Decision |
| --- | --- | --- |
| 1 | Approved e-invoicing platform? | GENERIX. Its interface has to be connected ([issue 2](https://github.com/syrom/P2P-concept/issues/2)) |
| 2 | Who reserves budgets? | Only the P2P system. PSFT receives results |
| 3 | Main account in PSFT? | The local account |
| 4 | Thresholds and approval limits? | Direct manager for every purchase, level 2 in addition above EUR 25,000, level 3 in addition above EUR 100,000. Sourcing event from EUR 50,000, tolerance 2 % and EUR 50 per line, automatic posting up to EUR 2,000 |
| 5 | Which countries? | FRA, GBR, SWE, GER, RUM, BUL, ESP, ITA, UKR, POL, JPN, AUS, CHN, USA, CAN, MAR, VIE, SGP, IND, BRA. Smaller ENTs receive 2,000 to 5,000 invoices per year, a few large ones 25,000 to 30,000, mainly in FRA and CAN. Planning value for the group: 250,000 per year, an estimate |
| 6 | Canada: store abroad or a copy? | Copy in Canada |
| 7 | Energy, telephone and similar? | Long-term contracts with a variable amount. Built, together with index clauses. The approval level follows the contract maximum. The agreed difference is at most 50 %, a yearly index increase at most 10 %. Accountants record index values, nobody can change them afterwards |
| 8 | Who confirms receipt when the requester is absent? | A named substitute, never the approver. A process for delegating approvals is added. Both are built |
| 8a | Substitute who is also the next manager? | A second person decides, the next manager above |
| 8b | Rules for substitutes? | At most 60 days. The direct manager may name the substitute too. Same ENT for receipts. If nobody is above the substitute, the absent approver decides personally. Supervision gets a finding above EUR 25,000 |
| 9 | Supplier onboarding and changes to supplier data? | Outside the P2P system |
| 10 | Purchases between ENTs? | Stay in PSFT |
| 11 | Protection of the event log? | Hash chain with an outside timestamp. People appear in the log only under a pseudonym from HRTB, which is not random and never changes. COMP decided this on 26 December 2026, on the responsibility of the project owner. This is built |
| 12 | Securities registered in the USA? | None assumed |

## Known limits of the prototype

- No real sign-in. Everyone can read everything. The reading rights exist and are tested in the target database, PostgreSQL.
- PSFT, KYRIBA and the supplier side are simulated.
- E-invoices are checked for correct sums, not for every rule of the standard. PunchOut is missing.
- Reading of PDFs and scans was measured on 31 public sample invoices, mostly German. Canadian and US layouts were only tested on pages made by the prototype itself. Handwriting is not supported. It needs a test with real supplier invoices before the pilot.
- An invoice line without a reference to the order line is not matched automatically. The purchaser decides.
- Contracts by use compare amounts, not meter readings or unit prices. All instalments of a contract have the same expected amount, also for heating in winter.
- Index clauses use one index with a yearly adjustment. Quarterly adjustment, minimum thresholds and mixed formulas are missing. Index values are typed in, not fetched.
- The French texts have not been reviewed by a native speaker. Master data has no French names yet ([issue 27](https://github.com/syrom/P2P-concept/issues/27)).
- Typed texts of the log are deleted after ten full years, an assumption. Documents, findings and the history of Flowable need deletion runs of their own ([issue 26](https://github.com/syrom/P2P-concept/issues/26)).
- Budget is only committed for years that already have a budget.
- Tax rules cover the demo cases, not all countries and exceptions. HST and Canadian provinces other than Québec are missing.
- One framework contract ends on 31 January 2027. After that date, S04 and S10 only start again after the demo data is reset.
- A return after full receipt is recorded, but has no process of its own yet.
- With Flowable, demo data is reset only by emptying both databases.
- Substitutions start and end with the daily control run or when somebody opens the purchase. There is no e-mail to the substitute yet.

The [GitHub issues](https://github.com/syrom/P2P-concept/issues) track the outstanding work.
