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
