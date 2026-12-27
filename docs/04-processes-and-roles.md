# Processes and roles

The diagrams, the executable BPMN files and the step tables come from one source: [`processes/build_processes.py`](../processes/build_processes.py) and `tools/build_docs.py`. Change those, not this file.

## The whole in one picture

```mermaid
flowchart LR
  N([Need]) --> R[Requisition to order]
  R -- no contract, high value --> S[Sourcing event]
  S --> R
  R --> G[Receive or confirm]
  G --> I[Invoice to voucher]
  C[Long-term contract] -- each instalment --> I
  I --> P[Post and hand over]
  P --> F[(PSFT)]
  P --> K[(KYRIBA)]
  A[Supervision] -. watches every step .-> R
  A -.-> I
  A -- finding --> V[Finding review]
```

The system starts with a need and ends when PSFT holds the voucher. Creating and executing payments belongs to PSFT and KYRIBA.

## Three buying channels

| Channel | When | Who orders |
| --- | --- | --- |
| Catalogue | A framework contract covers the item | The system, right after approval |
| Direct | No contract, below the sourcing threshold | A purchaser |
| Sourcing event | No contract, from the sourcing threshold (assumed EUR 50,000) | A purchaser, after at least three invitations |

The rule is a decision table that the business can read and change: [`purchase_channel.dmn`](../processes/purchase_channel.dmn).

## How approvers are found

```mermaid
flowchart TD
  A{Approval basis?} -- DPTMT_CODE --> B[Department manager from HRTB]
  B --> C{Net total above EUR 25,000?}
  C -- Yes --> D[Add level 2, the next manager up] --> E{Above EUR 100,000?}
  E -- Yes --> F[Add level 3, the next manager up] --> O
  C -- No --> O
  E -- No --> O
  A -- PROJ_CODE --> P[Project owner, level 1]
  P --> Q[Add people chosen for this requisition, any ENT]
  Q --> L[Add levels 2 and 3 above the owner, by the same amounts] --> O{Over budget?}
  O -- Yes --> K[Add the controller of the ENT] --> Z
  O -- No --> Z[Remove the requester, apply substitutes, make sure nobody decides twice]
```

- **Levels:** they add up. The direct manager approves every purchase, also below EUR 5,000. Level 2 joins above EUR 25,000, level 3 above EUR 100,000. Exactly EUR 25,000 still needs level 1 only. The net total counts, converted to EUR. The amounts sit in `approval_level`, per ENT and with validity dates.
- **DPTMT_CODE:** the route follows the reporting line in HRTB, starting with the manager of the department. If the requester is part of this line, it starts above the requester.
- **PROJ_CODE:** the requester picks approvers for each requisition from the people allowed for that project. They may work in any ENT. The project owner is always included and may be the only approver up to EUR 25,000. If the owner is the requester, the manager above the owner decides. Levels 2 and 3 are the managers above the owner.
- **Short reporting line:** if there are fewer managers than levels, the top manager is the last approver.
- **Top manager:** nobody stands above this person. The second approver of the ENT decides on their purchases, in the demo the chair of the audit committee. This person must not report to the requester. If nobody suitable is named, the requisition cannot be submitted.
- **Over budget:** each ENT names one controller. If the controller, or a manager above the controller, is the requester, the next person up decides, at the top the second approver.
- **Shared cost:** if a line is split, everybody who bears a part agrees to it: the manager of the other department or, with approval by PROJ_CODE, the owner of the other project.
- **Substitute:** a substitute never fills two places in one purchase. If the substitute is also the next manager up, the manager above that takes the second place. If nobody is left above, the substitution does not apply to this purchase and the absent approver decides.
- **Same person by rule:** if the rules name one person twice without any substitute, for example a project owner who was also chosen as approver, one decision counts for both.
- **Engine:** the approval route is built by an automatic step. Flowable receives the finished list and creates one task per person. This is why the route can differ for every requisition without changing the process.
- **Higher award:** if a sourcing event ends above the approved amount, a new round of approvals starts.

## Long-term contracts

A purchaser chooses how the price is set. The approvers always decide on the maximum of the contract, so a low estimate cannot avoid an approval level. The budget follows the expected amounts.

| | Fixed | By use | Tied to an index |
| --- | --- | --- | --- |
| Example | Insurance, leasing | Electricity, telephone | Rent |
| Entered | Amount per instalment | Expected amount, accepted difference in percent, maximum | Base amount, index, base quarter, first adjustment, highest yearly increase |
| Maximum | Sum of the instalments | As entered, otherwise expected total plus the accepted difference | Base amount with the highest increase every year |
| Invoice passes when it | Differs by at most 2 % | Stays within the accepted difference and below the maximum | Matches the formula within EUR 1 and stays below the maximum |
| Otherwise | A purchaser decides | A purchaser decides. Above the maximum only a new approval helps | Same as by use |

**Index formula:** base amount x value of the reference quarter / value of the base quarter. The reference quarter moves by one year with every adjustment. The result can rise or fall.

Example S31: EUR 12,000 a quarter, base ILAT 2025-Q2 = 137.15, adjustment on 1 November 2026 with 2026-Q2 = 138.01 ([INSEE](https://www.insee.fr/fr/statistiques/serie/001617112)). 12,000 x 138.01 / 137.15 = EUR 12,075.25. An invoice over EUR 12,316.76 is refused.

- **New index value:** an accountant copies it from the publisher. It cannot be changed later. All open instalments and the ordered budget are recalculated at once, and lease accounting in PSFT gets a message for leases. Until a value is recorded, the last known one counts and the invoice check says so.
- **Which index is allowed:** French law asks for a direct link between the index and the contract. For buildings, ILC, ILAT and ICC count as linked ([Code monétaire et financier, L112-2](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000024039949/)). Legal confirms the clause, the system does not.
- **Corrections:** a credit note or an invoice for a past period, for example after a meter reading, is outside the plan. A purchaser accepts or refuses it. The plan stays as it is.
- **Higher maximum:** a request of its own with a reason. The new maximum decides on the levels, not the increase. Until it is approved nothing changes.
- **Early warning:** supervision gets a finding as soon as invoices so far plus expected instalments exceed the maximum.

- **Confirming the service:** a bill by use has no goods receipt. The contract owner confirms service and quantity first, for example with the meter reading. If something is wrong, another purchaser decides. Whoever confirmed never decides on or releases that invoice.
- **End of a contract:** no contract renews itself. The owner hears of the notice date in time. A renewal is a new request with a new approval.
- **Termination:** a purchaser enters the last day and the reason. A day before the end of the notice period needs the agreement of the supplier. Instalments for later periods are cancelled and their budget is free again. If the last day falls inside a period, that instalment stays, and the supplier sends a credit note for the rest.

## Changing and ending early

| Situation | What happens | Who | Shown by |
| --- | --- | --- | --- |
| Approver wants something different | Sends the requisition back with a reason | Approver | S38 |
| Requisition was sent back, withdrawn or rejected | It becomes the draft of a new version. The new version gets all checks and approvals again. The old one stays readable | Requester | S39 |
| Not needed any more, no order yet | Withdraws it with a reason. The reserved budget is free again | Requester | S37 |
| The rest of an order will not come | Closes the order with a reason. The rest of the budget is free. What was received can still be invoiced | Requester or a purchaser of the ENT | S40 |
| Contract ends before its end date | Terminates it as described above | A purchaser of the ENT | S42 |

An order cannot be changed after it was sent. Close it and submit a new version of the need: this way every order matches its approval. An order with an open invoice, an open advance or a return cannot be closed.

## Splitting the cost

Each line of a requisition can be split by percent between departments and projects of the same ENT. The percentages add up to 100. Every share is checked against its own budget and the worst result counts. The invoice posts one line per share, and the last share takes the rounding difference. S41 shows a split of 70 to 30.

**Budget of a purchase:** the year of delivery decides, not the year of the request. If a project has a budget of the ENT, that one counts, otherwise the shared budget of the project.

## Reminders

| Working days without progress | What happens |
| --- | --- |
| 3 | The person gets a reminder. The step is marked as late in **My work** |
| 5 | The direct manager sees the step as well and can act: talk to the person or name a substitute |

Managers see late steps, they do not take the decision themselves. Weekends do not count, public holidays do, because they differ between ENTs. Both numbers sit in the `policy` table.

## Substitutes

A person who will be away names a substitute, and the substitute has to accept. If somebody is absent without notice, the direct manager can do this.

| Rule | Approvals | Receipts |
| --- | --- | --- |
| Who can be named | Anybody with the approver role | Somebody from the same ENT who is not above the absent person in the reporting line |
| Never allowed | Deciding on own requests, on requests of the own manager, or twice in one purchase | Confirming a purchase which this person approved, ordered or whose invoice this person released |
| Purchases already waiting | Move to the substitute and come back at the end | Can be confirmed by the substitute at once |
| The absent person | Cannot decide during the period. They can end it early | Can still confirm |
| What is recorded | Approver by rule and person who decided | Requester and person who confirmed |

- One person has one substitute per task and period, for at most 60 days at a time.
- Substitutes cannot be passed on: a substitute who is away in the same period is refused.
- Everybody can see who stands in for whom. No reason for the absence is stored, because it could be health data.
- Supervision sees all substitutions with the number of decisions, and gets a finding when a substitute approves an amount above the limit of level 2.

## Requisition to order

![Requisition to order](diagrams/process-requisition-to-order.svg)

Executable file: [`requisition_to_order.bpmn`](../processes/requisition_to_order.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Capture need | Requester | Person | Describes the need in words or picks catalogue items. Adds reason, DPTMT_CODE, PROJ_CODE, payment type. | Accounts, budget and approvers are shown before submission. PROJ_CODE is enforced where the ENT requires it. |
| Check and reserve budget | P2P system | Automatic | Compares the net amount in EUR with the free budget and reserves it. | Over budget: extra approval or hard stop, set per budget. |
| Build approval route | P2P system | Automatic | Builds the list of approvers from HRTB hierarchy or project. | Never contains the requester. Applies approval levels and substitutes. A substitute never fills two places. |
| Approve, send back or reject | Approver | Person | Approves or rejects, one person after the other. | Only the named person or the active substitute, as of today. A rejection needs a reason. |
| Release reservation | P2P system | Automatic | Frees the reserved budget and informs the requester. | Runs on every rejection. |
| Run sourcing event | Purchaser | Sub-process | Starts the sourcing event. | Required from the sourcing threshold when no contract covers the need. |
| Check and place order | Purchaser | Person | Checks supplier, price and terms and places the order. | The requester cannot order for themselves. |
| Create and send order | P2P system | Automatic | Creates the order, moves the budget from reserved to ordered, sends the order. | Catalogue orders skip the purchaser because price and supplier are already contracted. |

## Sourcing event (RFQ)

![Sourcing event (RFQ)](diagrams/process-sourcing-event.svg)

Executable file: [`sourcing_event.bpmn`](../processes/sourcing_event.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Select bidders and deadline | Purchaser | Person | Chooses at least three suppliers and a deadline. | The minimum number of bidders is checked. |
| Send invitations | P2P system | Automatic | Sends the same request to every bidder. | Invitations are logged. |
| Submit offers | Supplier | External | Sends price and delivery time. | In production, offers stay sealed until the deadline. |
| Compare offers and award | Purchaser | Person | Compares offers by weighted score and awards. | An award needs a written reason, also when the best score wins. |
| Record award and reason | P2P system | Automatic | Stores the winner and compares the award with the approved amount. | A higher amount goes back to the approvers. |

## Receive goods or confirm service

![Receive goods or confirm service](diagrams/process-receive-and-confirm.svg)

Executable file: [`receive_and_confirm.bpmn`](../processes/receive_and_confirm.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Deliver goods or service | Supplier | External | Delivers goods or performs the service, in one or several parts. |  |
| Confirm quantity or service | Requester | Person | Confirms the quantity or the service performed. Can record a return. | Only the requester or the named substitute, never an approver or the buyer of this purchase, and never more than ordered. |
| Update order and accrual | P2P system | Automatic | Updates open quantities. Received but not invoiced feeds the accrual list. | Basis for period-end accruals. |

## Invoice to voucher

![Invoice to voucher](diagrams/process-invoice-to-voucher.svg)

Executable file: [`invoice_to_voucher.bpmn`](../processes/invoice_to_voucher.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Read and keep original | P2P system | Automatic | Stores the original file and its fingerprint, reads the structured data. | The original is never changed. Unknown suppliers are rejected. |
| Determine tax per line | P2P system | Automatic | Finds the tax treatment for each line from the dated rule table. | Several treatments on one invoice are normal. No rule means a person decides. |
| Match order and receipt | P2P system | Automatic | Compares invoice with order, receipt or contract instalment. Checks duplicates and bank account. | Tolerances for price. No receipt, no payment. |
| Resolve price or quantity | Purchaser | Person | Accepts or refuses a price or quantity difference. | Needs a reason. An accepted difference creates a finding for supervision. |
| Resolve tax, bank or duplicate | AP accountant | Person | Decides on tax, bank account, duplicate or missing order. | Duplicates, changed bank accounts and invoices without order can only be refused. |
| Refuse invoice with reason | P2P system | Automatic | Refuses the invoice and informs the supplier. | French invoices return the status 'Refusée' through the approved platform. |
| Review and release | AP accountant | Person | Checks the coding, changes the local account if needed, releases. | Not possible for the requester, an approver or whoever confirmed the receipt. |
| Post and hand over | P2P system | Sub-process | Creates the balanced posting and hands it over. | Clean invoices up to the automatic limit arrive here without a person. |

## Post and hand over by payment type

![Post and hand over by payment type](diagrams/process-post-and-hand-over.svg)

Executable file: [`post_and_hand_over.bpmn`](../processes/post_and_hand_over.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Voucher for the pay cycle | P2P system | Automatic | Voucher for the normal PSFT pay cycle, also for recurring invoices. | Due date from the agreed term. |
| Voucher marked as direct debit | P2P system | Automatic | Voucher marked as collected by the supplier, with mandate. | PSFT must not pay it again. |
| Clear against card account | P2P system | Automatic | Posts against the card clearing account. | No supplier payment. PSFT clears the monthly card statement. |
| Book advance, deduct later | P2P system | Automatic | Books the advance as a receivable from the supplier. | The final invoice deducts it. An advance is never an expense. |
| Offset credit note | P2P system | Automatic | Creates a negative voucher linked to the original invoice. | PSFT nets it with the next payment. |
| Load voucher data | PSFT and KYRIBA | Automatic | Loads voucher, accounting lines, payment data, tax per line and prepaid schedule. | Each message has a unique key, so a repeat has no effect. |
| Read answer of PSFT | PSFT and KYRIBA | Automatic | Reads the voucher number or the error from PSFT. Asset data follows once the voucher exists. | Without a voucher number the invoice stays open and nothing reaches KYRIBA. |
| Correct in PSFT, send again | AP accountant | Person | Removes the cause in PSFT, for example a missing payment address, and sends the voucher again. | Needs a reason. The posting is closed: this step cannot change accounts or amounts. |
| Send payment forecast | PSFT and KYRIBA | Automatic | Sends amount, currency and due date for the cash forecast. | Information only. No payment order. |

## Long-term contract

![Long-term contract](diagrams/process-long-term-contract.svg)

Executable file: [`long_term_contract.bpmn`](../processes/long_term_contract.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Record terms and instalments | Purchaser | Person | Records terms, notice period, instalments, mandate, lease flag and how the price is set. A higher maximum for a running contract starts here too. | Price models are listed under Long-term contracts. Leases are marked for IFRS 16 review. |
| Check budget, build route | P2P system | Automatic | Checks the budget of the first year and builds the approval route. | A contract over a blocked budget ends here. A change is checked with the additional amount. |
| Approve contract | Approver | Person | Approves the maximum of the contract. | The level follows from the maximum, not from one instalment or the expected total. |
| Release reservation | P2P system | Automatic | Gives the reserved budget back after a refusal. |  |
| Plan instalments | P2P system | Automatic | Creates the instalment plan and commits budget year by year, or puts an approved change in force. | Later years are charged to their own budget. A new index value recalculates the open instalments. |
| Next instalment due | P2P system | Timer | Waits for the next due date. | A missing invoice becomes visible. |
| Receive instalment invoice | P2P system | External | Takes the invoice of this instalment. | One instalment at a time. An early invoice brings the due date forward, a second one waits. |
| Confirm service and quantity | Purchaser | Person | Contracts by use only: confirms that the service was received and the quantity is right. | The contract owner or the substitute for receipts. A no becomes a deviation, which another purchaser decides. |
| Process invoice | P2P system | Sub-process | Processes the instalment invoice. | Compared with the plan, the agreed range or the index formula, and with the approved maximum. No separate order or receipt. |

## Invoice without embedded data

![Invoice without embedded data](diagrams/process-paper-intake.svg)

Executable file: [`paper_intake.bpmn`](../processes/paper_intake.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Read page and propose data | P2P system | Automatic | Reads the words of the page, from the PDF text or with Tesseract, and proposes the invoice fields with a confidence. | Works inside our own system, no page leaves it. Fields that are not found stay empty. The same file is taken only once. |
| Compare data with the page | AP accountant | Person | Compares each field with the picture of the page, corrects it, and confirms or returns the page. | No invoice exists without this step. Whoever types the supplier, the bank account, the currency or an amount by hand cannot release the invoice. The log keeps every corrected header field. |
| Send back to supplier | P2P system | Automatic | Tells the supplier what is missing. | Without a known order the accountant informs the sender by hand. |

## Naming a substitute

![Naming a substitute](diagrams/process-substitution.svg)

Executable file: [`substitution.bpmn`](../processes/substitution.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Name substitute and period | Absent person | Person | Names a substitute for approvals or for receipts, with first and last day. | Only the absent person or their direct manager. At most 60 days at a time. The rules are listed under Substitutes. |
| Accept or decline | Substitute | Person | Accepts or declines. | Nobody becomes a substitute without agreeing. The rules are checked again. |
| Activate and hand over open approvals | P2P system | Automatic | Makes the substitution valid for its period and moves approvals that already wait. | Every move is logged. Approvals go back when the period ends or somebody ends it early. |

## Daily supervision run

![Daily supervision run](diagrams/process-supervision.svg)

Executable file: [`supervision.bpmn`](../processes/supervision.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Start and end substitutions | P2P system | Automatic | Starts and ends the substitutions of the day and moves open approvals. | Requests without an answer end with their period. |
| Run automatic controls | P2P system | Automatic | Runs rule checks: order splitting, large approvals by substitutes, notice dates, payment terms, and compares the engine with the documents. | The rules are listed in the controls section below. |
| Compare with PSFT | P2P system | Automatic | Compares all posted invoices with the vouchers in PSFT, in both directions, and takes over the payment status. | A missing, unknown or different voucher becomes a finding. |
| Verify event log | P2P system | Automatic | Recalculates every fingerprint in the event log and every seal. | The first altered entry, or the first seal that no longer fits, is named and becomes a finding. |

## End a purchase early

![End a purchase early](diagrams/process-early-end.svg)

Executable file: [`early_end.bpmn`](../processes/early_end.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Release budget, inform supplier | P2P system | Automatic | Gives the unused budget back, cancels open approvals, bids and later instalments, and informs the supplier. | Same reasoned step for a withdrawn requisition, a closed order and a terminated contract. What was delivered is still invoiced and paid. |

## Hourly seal of the event log

![Hourly seal of the event log](diagrams/process-log-seal.svg)

Executable file: [`log_seal.bpmn`](../processes/log_seal.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Check new entries and last seal | P2P system | Automatic | Recalculates the last seal and every entry after it. | An altered log is never sealed. Supervision gets a finding. |
| Seal the closed hours | P2P system | Automatic | Seals the entries of each closed hour with one fingerprint. | Planned: a qualified timestamp for each seal ([issue 9](https://github.com/syrom/P2P-concept/issues/9)). Without it, a seal proves nothing against a person who can also change the seals. |

## Review of a finding

![Review of a finding](diagrams/process-finding-review.svg)

Executable file: [`finding_review.bpmn`](../processes/finding_review.bpmn)

| Step | Who | Type | What happens | Control or rule |
| --- | --- | --- | --- | --- |
| Review finding | Supervision | Person | Reviews a finding and writes a conclusion. | Supervision reads everything but cannot approve, order or post. |
| Agree corrective action | Supervision | Person | Agrees the corrective action with the process owner. |  |
| Record conclusion | P2P system | Automatic | Stores the conclusion in the event log. |  |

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
