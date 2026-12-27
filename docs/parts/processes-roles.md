## Roles and their actions

| Action | Requester | Approver | Purchaser | AP accountant | Supervision |
| --- | --- | --- | --- | --- | --- |
| Create a requisition | Yes | Yes, as an employee | Yes, as an employee | Yes, as an employee | Yes, as an employee |
| Approve, reject or send back | No | If named in the route, never own requests | No | No | No |
| Run a sourcing event, award | No | No | Yes, never own requests | No | No |
| Place an order | No | No | Yes, never own requests | No | No |
| Create or terminate long-term contracts, request a higher maximum, release catalogue prices | No | No | Yes | No | No |
| Confirm a service by use | No | No | Own contracts | No | No |
| Withdraw or change a requisition | Own | No | No | No | No |
| Close an order early | Own orders | No | Yes | No | No |
| See late steps of direct staff | Yes, as a manager | Yes, as a manager | Yes, as a manager | Yes, as a manager | Yes |
| Record published index values | No | No | No | Yes | No |
| Confirm receipt, record a return | Own orders | As named substitute, never for a purchase they approved | As named substitute, never for an order they placed | As named substitute, never if they released the invoice | As named substitute |
| Name a substitute for approvals | No | For themselves and direct staff | No | No | No |
| Name a substitute for receipts | For themselves | For themselves and direct staff | For themselves | For themselves | For themselves |
| Decide on price and quantity differences | No | No | Yes | No | No |
| Decide on tax, bank account, duplicate, missing order | No | No | No | Yes | No |
| Compare an invoice page with the proposed values, confirm or return it | No | No | No | Yes, never for purchases they requested or approved | No |
| Change the local account, release to PSFT | No | No | No | Yes, never for purchases they requested or approved | No |
| Run controls, review findings, verify the log | No | No | No | No | Yes |
| Read | Own purchases | Purchases to approve | Assigned ENTs | Assigned ENTs | All ENTs |

Two more roles exist once per ENT. The **controller** decides on purchases above budget. The **second approver** decides where nobody stands above the requester. Both are assigned like every other role, not fixed in the software.

In the prototype every role can read everything, so that testers can follow a purchase. The PostgreSQL target restricts reading by ENT.

## Controls

| Control | Type | Where | Shown by |
| --- | --- | --- | --- |
| Requester cannot approve, order or decide on own purchase | Prevents | Application and database trigger | S18 |
| Approver, or whoever confirmed the receipt, cannot release the invoice of the same purchase | Prevents | Application | Automated test |
| A substitute never approves twice in one purchase | Prevents | Approval route and database trigger | S27 |
| An approver never confirms the receipt of the same purchase | Prevents | Application and database trigger | S28 |
| Approval levels by amount, never by own staff | Prevents | Approval route | S01, S05, S26 |
| Whoever confirmed a service by use never decides on or releases its invoice | Prevents | Application | Automated test |
| Purchases of the top manager need the second approver | Prevents | Approval route | S43 |
| Everybody who bears a part of the cost agrees | Prevents | Approval route | S41 |
| Budget stop or extra approval | Prevents | Before approval | S14, S22 |
| No order, no payment | Prevents | Invoice check | S25 |
| No receipt, no payment | Prevents | Quantity match | S21 |
| Price tolerance, 2 % and EUR 50 per line | Prevents | Price match | S13 |
| Contract invoices never exceed the approved maximum | Prevents | Invoice check and again when accepting | Automated test |
| Whoever typed the supplier, bank account, currency or an amount from a page cannot release that invoice | Prevents | Application and database trigger | Automated test |
| A confirmed page and its values never change | Prevents | Database trigger | Automated test |
| Purchasers cannot record the index values of their contracts | Prevents | Application and row rule in the database | Automated test |
| Duplicate invoice | Prevents | Application and unique database index | S17 |
| Bank account differs from the PSFT master | Prevents | Invoice check | S16 |
| Tax charged differs from the tax rule | Prevents | Tax check | Automated test |
| Debits equal credits | Prevents | Database trigger at commit | All |
| Possible order splitting below the sourcing threshold or an approval level | Detects | Daily control | Automated test |
| Several colleagues buy from one supplier, together above the sourcing threshold | Detects | Daily control | Automated test |
| Step waits for 3 or 5 working days | Detects | Daily control, reminder and escalation | Automated test |
| Large approval by a substitute | Detects | Daily control | S27 |
| Contract will exceed its maximum | Detects | After every posting and index value | Automated test |
| Contract notice date is near, payment term too long | Detects | Daily control | Demo data |
| Blocked attempts | Detects | Logged and raised as a finding | S18 |
| Event log or seal altered | Detects | Hourly for new entries, daily for all, and on demand | Automated test, audit page |

Tolerances and thresholds sit in the `policy` table, approval levels in `approval_level`. Both change without a software release.
