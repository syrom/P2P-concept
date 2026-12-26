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
  O -- Yes --> K[Add the group controller] --> Z
  O -- No --> Z[Remove the requester, apply substitutes, make sure nobody decides twice]
```

- **Levels:** they add up. The direct manager approves every purchase, also below EUR 5,000. Level 2 joins above EUR 25,000, level 3 above EUR 100,000. Exactly EUR 25,000 still needs level 1 only. The net total counts, converted to EUR. The amounts sit in `approval_level`, per ENT and with validity dates.
- **DPTMT_CODE:** the route follows the reporting line in HRTB, starting with the manager of the department. If the requester is part of this line, it starts above the requester.
- **PROJ_CODE:** the requester picks approvers for each requisition from the people allowed for that project. They may work in any ENT. The project owner is always included. Levels 2 and 3 are the managers above the owner.
- **Short reporting line:** if there are fewer managers than levels, the top manager is the last approver.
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
