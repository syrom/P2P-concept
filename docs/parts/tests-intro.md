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
| Supervision | Nadia Fournier, FR01 | Findings and the log check |

Things to try that should fail: approve your own requisition, order for yourself, change one log entry secretly (Audit and controls, as Nadia Fournier), send an invoice twice.

## Automated tests

| Suite | What it proves | Command |
| --- | --- | --- |
| Prototype | All 25 cases end as expected, postings balance, budgets are released, blocked actions stay blocked | `cd prototype && python -m pytest tests` |
| PostgreSQL | Triggers, segregation of duties, row-level security, parallel log writers, full prototype data load | `P2P_PG_URL=... python -m pytest tests/postgres` |
| Flowable | The BPMN and DMN files run on the engine with run-time approvers | `cd tests/flowable && mvn test` |

