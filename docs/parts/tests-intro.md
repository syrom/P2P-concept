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

