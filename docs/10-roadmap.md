# Roadmap and open points

## Steps

The order matters more than dates. A schedule needs the team size and PSFT's release calendar, which are not known yet.

| Step | Content | Finished when |
| --- | --- | --- |
| 0. Decide | Open points below, e-invoicing platform, test load into PSFT, comparison with PeopleSoft eProcurement | One voucher of each payment type is in the PSFT test system. Decision to build confirmed |
| 1. Foundation | PostgreSQL, Flowable, sign-in, rights, interfaces HRTB and PSFT, automated builds | All 25 test cases run on the target platform |
| 2. Pilot | MOTHER, one department, catalogue and one-off purchases, standard payment | One full month closed. Internal audit has checked the evidence |
| 3. Full scope in France | Long-term contracts, sourcing, advances, direct debit, card, assets | All payment types in live use |
| 4. EU ENTs | Country by country, with tax rules, accounts, languages, works councils | Country checklist signed by tax and legal |
| 5. Canada and USA | Storage in Canada, French interface, state taxes, PDF invoices | As step 4 |
| 6. Rest of the world | One by one | As step 4 |

The AI functions beyond intake start after step 2. They need real data for testing.

## Decisions needed from COMP

| No. | Question | Why it matters | Suggestion |
| --- | --- | --- | --- |
| 1 | Is there already an approved e-invoicing platform? | Legal duty since September 2026 | If not, choose one now, separately from this project |
| 2 | Is PSFT Commitment Control in use? | Two systems must not reserve the same budget | Check in the P2P system, PSFT only receives results |
| 3 | Are the local or the group accounts the main accounts in PSFT? | Mapping of every posting | Local as main account |
| 4 | Which thresholds, tolerances and approval limits apply? | All values are placeholders | Internal control defines them |
| 5 | Which countries belong to "mostly EU" and "Rest-of-World"? | Tax, e-invoicing, retention | List with number of invoices per ENT |
| 6 | Canada: permission to store abroad or a copy in Canada? | Legal duty | Copy in Canada, faster and independent of the authority |
| 7 | Suppliers without order, such as energy or telephone? | "No order, no payment" would stop them | Handle as long-term contracts with a variable amount |
| 8 | Who confirms receipt if the requester is absent? | Invoices would wait | Substitute as for approvals, never the approver |
| 9 | Who keeps the supplier master clean? | Onboarding is out of scope, but fraud often starts there | Stays with the PSFT team, with a second person for bank changes |
| 10 | Do ENTs buy from each other? | Not included as decided | Continue in PSFT |

## Known limits of the prototype

- No real sign-in. Everyone can read everything.
- PSFT, KYRIBA and the supplier side are simulated.
- Invoices are read in UBL only. PunchOut and PDF reading are missing.
- Contract instalments have fixed amounts. Index clauses and variable use are missing.
- Tax rules cover the demo cases, not all countries and exceptions. HST and Canadian provinces other than Québec are missing.
- One framework contract ends on 31 January 2027. After that date, S04 and S10 only start again after the demo data is reset.
- The container files are written but were not built, because no Docker was available in the development environment.

The [GitHub issues](https://github.com/syrom/P2P-concept/issues) track the outstanding work.
