# Test cases

Generated from [`prototype/app/scenarios.py`](../prototype/app/scenarios.py) by `tools/build_docs.py`.

## How to test

1. Start the prototype as described in the [README](../README.md).
2. Open **Processes and tests**. Every standard purchase is a test case.
3. Choose **Start again**, then **Play next step for me**. Or switch the person at the top right and do the step yourself.
4. Use the tabs on the transaction: **Documents**, **Process**, **Audit trail** and **Messages**.

To look at one role, pick a person at the top right and open **My work**.

| Role | Person to choose | What waits at the start |
| --- | --- | --- |
| Requester | Camille Laurent, FR01 | Follow own requests, create a new one |
| Approver | Hugo Martin, FR01 | One requisition |
| Budget approver | Luc Moreau, FR01 | One requisition over budget |
| Purchaser | Marc Petit, FR01 | An award, an order and a price difference |
| AP accountant | Claire Dubois, FR01 | Wrong bank account, missing tax rule, invoice without order |
| AP accountant, North America | Ryan Cooper, US01 | A scanned invoice from Québec to compare with its data (S33) |
| Second AP accountant | Yves Morel, FR01 | Releases invoices whose amounts a colleague typed |
| Supervision | Nadia Fournier, FR01 | Findings and the log check |

To see an index clause at work:

1. As Marc Petit, create a long-term contract for rent tied to ILC, base quarter 2025-Q2, first instalment and first adjustment on 1 December 2026, highest increase 3 %. Choose "Play next step for me" until the contract is running. The instalments keep the base amount, because the value for 2026-Q2 is missing.
2. As Claire Dubois, open **Contracts and catalogues** and record ILC 2026-Q2 = 137.16, published on 23 September 2026 ([INSEE](https://www.insee.fr/fr/statistiques/serie/001532540)).
3. Open the contract again. All instalments are 0.26 % higher.

To see the second accountant at work:

1. As Ryan Cooper, open the invoice of S33 from **My work**. Change the net amount of the page to a wrong value: the system refuses it, because the sums do not match.
2. Correct it again, but enter any bank account in **Bank account (IBAN)** and confirm. The invoice stops, because the account differs from the supplier master.

To change a purchase on the way:

1. As Hugo Martin, open "Whiteboards for project rooms" from **My work**, write a comment and choose **Send back**.
2. As Camille Laurent, open it and choose **Change and submit again**. Change the quantity, then choose **Split the cost of line 1** and give half to FR-FIN. A second approver appears, because FR-FIN bears a part.
3. Submit it, then open **Withdraw this requisition** and give a reason. The budget is free again.

A reminder is visible as Philippe Garnier in **My work**: steps of his staff that wait for five working days or more.

Your own files work too: **Invoices and postings**, **Import invoice**. Use invented invoices only.

Things to try that should fail: approve your own requisition, confirm the receipt of a purchase you approved, name your manager as substitute for your receipts, order for yourself, change one log entry secretly (Audit and controls, as Nadia Fournier), send an invoice twice, record an index value as a purchaser, accept a contract invoice above the approved maximum.

## Automated tests

| Suite | What it proves | Command |
| --- | --- | --- |
| Checks | No known error pattern, types fit, no package with a known weakness, no secret in the history | `ruff check . && ruff format --check . && mypy`, details in the [workflow](../.github/workflows/tests.yml) |
| Prototype | All cases end as expected, postings balance, budgets are released, blocked actions stay blocked | `cd prototype && python -m pytest tests` |
| PostgreSQL | Triggers, segregation of duties, visible and changeable rows for every person, parallel log writers, full prototype data load | `P2P_PG_URL=... python -m pytest tests/postgres` |
| Flowable engine | The BPMN and DMN files run on the engine with run-time approvers | `cd tests/flowable && mvn test` |
| Flowable server | All cases give the same steps, postings and budgets as in the built-in mode, also when connections break | `cd prototype && FLOWABLE_TEST_URL=http://localhost:8090/flowable-rest python -m pytest tests/test_flowable.py` |
| Container | The image starts and one purchase runs to its posting, with and without Flowable | `python tools/smoke.py http://localhost:8000` |

Without `FLOWABLE_TEST_URL` the prototype suite skips the tests of the Flowable server and says so. A green run without that address therefore says nothing about Flowable. The pages used to test the text recognition were made by the prototype itself; the measurement with public samples was done once ([docs/02](02-framework-evaluation.md)).

The Flowable server test empties the engine it is pointed at. Use one that holds nothing else. GitHub runs all suites for every pull request ([workflow](../.github/workflows/tests.yml)).


## Test cases

| No. | Purchase | ENT | Shows | Expected result |
| --- | --- | --- | --- | --- |
| S01 | One-off goods, direct expense | FR01 | One-off, Goods, DPTMT approval, EU VAT, Standard invoice, Automatic posting | Complete; approvers: hugo; tax codes: FR-I20; posted by: SYSTEM |
| S02 | Consulting from another EU country | FR01 | One-off, Service, DPTMT approval, Reverse charge, Standard invoice | Complete; approvers: hugo; tax codes: FR-RC20; gross: 18,000.00 |
| S03 | Laptops from a catalogue, capitalised | FR01 | Framework contract, Catalogue, Asset, Automatic order, EU VAT | Complete; approvers: hugo; assets: 1; group accounts: 218300, 445620, 404000 |
| S04 | Two VAT rates on one invoice | FR01 | Framework contract, Catalogue, Several VAT rates, Goods | Complete; tax codes: FR-I055, FR-I20; tax: 262.00 |
| S05 | Office rent, quarterly | FR01 | Long-term contract, Recurring invoice, Service, EU VAT | Running contract; approvers: hugo, isabelle; group accounts: 613200, 445660, 401000 |
| S06 | Annual insurance, prepaid | FR01 | Long-term contract, Advance for staggered service, Prepaid expense, VAT exempt | Complete; approvers: philippe; group accounts: 486000, 401000; months of prepaid release: 12 |
| S07 | Forklift leasing by direct debit | DE01 | Long-term contract, Direct debit, Lease review (IFRS 16), EU VAT | Running contract; approvers: anna, karl; group accounts: 613500, 445660, 401000; tax codes: DE-V19 |
| S08 | Card purchase, supplier charges no tax | US01 | Company card, US use tax, Goods, Automatic posting | Complete; group accounts: 606300, 447100, 467000; tax codes: TX-825; self-assessed tax: 59.40 |
| S09 | Machine with 30 % advance | ES01 | Advance payment, Asset, Final invoice deducts advance, EU VAT | Complete; approvers: javier, philippe; group accounts: 409100, 215400; assets: 1; payable in total: 50,820.00 |
| S10 | Return and credit note | FR01 | Credit note, Return, Catalogue, Goods | Complete; payable in total: 2,940.00 |
| S11 | Project purchase across entities | DE01 | PROJ_CODE approval, Approvers chosen per requisition, Cross-entity, Service | Complete; approvers: isabelle, karl, karen, luc, philippe; tax codes: DE-V19 |
| S12 | Campaign in Québec | CA01 | GST and QST, PROJ_CODE mandatory, Foreign currency, Service | Complete; approvers: olivier; tax codes: CA-GST5, QC-QST; tax: 2,770.38 |
| S13 | Invoice price above order | FR01 | Price tolerance, Purchaser decision, Goods | Complete; exceptions: PRICE |
| S14 | Budget exceeded, extra approval | SG01 | Budget check, Budget override, DPTMT approval | Complete; approvers: priya, philippe, luc; tax codes: SG-T9 |
| S15 | Sourcing event with three offers | FR01 | RFQ, New approval after award, Asset, DPTMT approval | Complete; approvers: hugo, isabelle, hugo, isabelle; assets: 1 |
| S16 | Changed bank account on invoice | FR01 | Fraud check, Refused invoice, Correct invoice follows | Complete; exceptions: BANK_MISMATCH; refused invoices: 1 |
| S17 | Duplicate invoice | DE01 | Duplicate check, Refused invoice | Complete; exceptions: DUPLICATE, QUANTITY; refused invoices: 1 |
| S18 | Purchaser tries to order for herself | FR01 | Segregation of duties, Blocked attempt | Complete; approvers: philippe; blocked attempts: 1 |
| S19 | Rejected requisition | FR01 | Rejection, Budget released | Rejected |
| S20 | Substitute approves | US01 | Delegation, US sales tax, Catalogue, Automatic order | Complete; approvers: karen; tax codes: TX-825; tax: 125.98 |
| S21 | Two deliveries, two invoices | DE01 | Partial receipt, Partial invoice, Accrual, Goods | Complete; invoices: 2; payable in total: 4,379.20 |
| S22 | Budget blocked | DE01 | Budget check, Hard stop | Budget blocked |
| S23 | Import from the USA | FR01 | Import VAT, Foreign currency, Goods | Complete; tax codes: FR-IM20; gross: 6,200.00 |
| S24 | No tax rule for this purchase | ES01 | Tax review, Accountant decision, Foreign currency, Service | Complete; exceptions: TAX_REVIEW; tax codes: ES-RC21 |
| S25 | Invoice without order | FR01 | No order, no payment, Refused invoice | Refused; exceptions: NO_APPROVAL; refused invoices: 1 |
| S26 | Large purchase, three approval levels | FR01 | Three approval levels, Framework contract, Catalogue, Asset | Complete; approvers: hugo, isabelle, philippe; approval levels: 1, 2, 3; assets: 1 |
| S27 | Substitute needs a second person | US01 | Delegation, Second person, Two approval levels, US sales tax, Goods | Complete; approvers: karen, philippe; approval levels: 1, 2 |
| S28 | Substitute confirms the receipt | DE01 | Receipt by substitute, Segregation of duties, Goods | Complete; receipt confirmed by: jonas; blocked attempts: 1 |
| S29 | Electricity, billed by use | FR01 | Contract by use, Approval of the maximum, Correction after meter reading, Service, EU VAT | Running contract; approvers: hugo, isabelle; approval levels: 1, 2; group accounts: 606100, 445660, 401000; exceptions: SETTLEMENT; invoices: 2; gross: 2,520.00 |
| S30 | Telephone bill outside the agreed range | DE01 | Contract by use, Price difference, Purchaser decision, Direct debit | Running contract; approvers: anna; approval levels: 1; group accounts: 626000; exceptions: AMOUNT; tax codes: DE-V19; gross: 1,445.85 |
| S31 | Rent tied to an index | FR01 | Contract with an index, Index clause, Refused invoice, Three approval levels | Running contract; approvers: hugo, isabelle, philippe; approval levels: 1, 2, 3; group accounts: 613200; exceptions: AMOUNT; refused invoices: 1; gross: 14,490.30 |
| S32 | Higher maximum for a running contract | DE01 | Contract change, New approval, Contract by use | Complete; approvers: anna; approval levels: 1; invoices: 0 |
| S33 | Scanned invoice from Québec | CA01 | Invoice without embedded data, Text recognition, Compared by an accountant, GST and QST, Service | Complete; tax codes: CA-GST5, QC-QST; gross: 6,070.68; format: PAGE; pages: CONFIRMED |
| S34 | US invoice as a plain PDF | US01 | Invoice without embedded data, Compared by an accountant, US sales tax, Goods | Complete; tax codes: TX-825; gross: 2,792.85; format: PAGE; pages: CONFIRMED |
| S35 | Incomplete page goes back | CA01 | Invoice without embedded data, Page returned to supplier, Correct invoice follows, GST and QST | Complete; tax codes: CA-GST5, QC-QST; invoices: 1; format: PAGE; pages: RETURNED, CONFIRMED |
| S36 | PSFT refuses the voucher | FR01 | One-off, Goods, PSFT refuses the voucher, Voucher sent again, Automatic posting, EU VAT | Complete; approvers: hugo; tax codes: FR-I20; posted by: SYSTEM; attempts at PSFT: 2 |
| S37 | Withdrawn before the last approval | FR01 | One-off, Withdrawn by the requester, Budget released | Withdrawn; approvers: hugo; invoices: 0 |
| S38 | Sent back by the approver | FR01 | One-off, Goods, Sent back with a reason, Budget released | Sent back; approvers: hugo; invoices: 0 |
| S39 | Changed and submitted again | FR01 | One-off, Goods, New version of a requisition, Wanted delivery date, EU VAT | Complete; approvers: hugo; tax codes: FR-I20; gross: 1,332.00 |
| S40 | Order closed after a part delivery | FR01 | One-off, Goods, Part delivery, Order closed early, Budget released, EU VAT | Complete; approvers: hugo; invoices: 1; gross: 1,224.00 |
| S41 | Cost split between two departments | FR01 | One-off, Service, Split coding, Approval by the second department, Reverse charge | Complete; approvers: hugo, philippe; tax codes: FR-RC20; gross: 9,200.00; cost per department: FR-FIN 2760, FR-OPS 6440 |
| S42 | Contract terminated early | FR01 | Long-term contract, Recurring invoice, Terminated with notice, Budget released, EU VAT | Running contract; approvers: hugo; invoices: 1; gross: 2,160.00 |
| S43 | Purchase by the top manager | FR01 | One-off, Service, Second approver, Reverse charge | Complete; approvers: helene; approval levels: 1; tax codes: FR-RC20; gross: 5,600.00 |

## Coverage of the brief

| Requirement | Test cases |
| --- | --- |
| One-off purchase with a single order | S01, S02, S13 |
| Framework contract with catalogue | S03, S04, S10, S20, S26 |
| Long-term contract: rent, insurance, leasing | S05, S06, S07 |
| Long-term contract by use: electricity, telephone | S29, S30 |
| Long-term contract with an index clause | S31 |
| Higher maximum for a running contract | S32 |
| Service | S02, S11, S12, S24 |
| Goods for immediate use, direct P&L | S01, S04, S13, S21 |
| Asset, capitalised and depreciated | S03, S09, S15, S26 |
| Standard invoice through the pay cycle | S01, S02 |
| Recurring invoice | S05 |
| Direct debit | S07 |
| Credit card | S08 |
| Advance, one-off | S09 |
| Advance for staggered service delivery | S06 |
| Supplier credit note | S10 |
| PDF, scan or photo without embedded data | S33, S34, S35 |
| Voucher refused by PSFT and sent again | S36 |
| EU VAT, domestic | S01, S09 |
| EU VAT, reverse charge | S02, S24 |
| Import VAT | S23 |
| Several VAT treatments on one invoice | S04 |
| Canadian GST and QST | S12, S33, S35 |
| US sales tax and use tax | S08, S20, S34 |
| Rest of the world | S14 |
| DPTMT_CODE approval along the hierarchy | S01, S02, S03 |
| Approval levels 1, 2 and 3 by amount | S01, S05, S26 |
| PROJ_CODE approval chosen per requisition, across ENTs | S11 |
| PROJ_CODE mandatory for one ENT | S12 |
| Local account chosen below one group account | S01, S08, S17 |
| Budget and commitment check | S14, S19, S22 |
| Sourcing event | S15 |
| Segregation of duties | S18 |
| Substitute for approvals, with a second person for the next level | S20, S27 |
| Substitute for receipts | S28 |
| Fraud and error checks | S16, S17, S25 |
| Partial delivery and accrual | S21 |
| Withdraw, send back, change and submit again | S37, S38, S39 |
| Order closed before the rest arrives | S40 |
| Cost of one line split between departments or projects | S41 |
| Contract terminated before its end | S42 |
| Purchase by the top manager | S43 |
