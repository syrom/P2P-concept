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
  O -- No --> Z[Remove the requester and duplicates, apply substitutes]
```

- **Levels:** they add up. The direct manager approves every purchase, also below EUR 5,000. Level 2 joins above EUR 25,000, level 3 above EUR 100,000. Exactly EUR 25,000 still needs level 1 only. The net total counts, converted to EUR. The amounts sit in `approval_level`, per ENT and with validity dates.
- **DPTMT_CODE:** the route follows the reporting line in HRTB, starting with the manager of the department. If the requester is part of this line, it starts above the requester.
- **PROJ_CODE:** the requester picks approvers for each requisition from the people allowed for that project. They may work in any ENT. The project owner is always included. Levels 2 and 3 are the managers above the owner.
- **Short reporting line:** if there are fewer managers than levels, the top manager is the last approver.
- **Substitute:** if the substitute is also the next manager up, one decision covers both levels.
- **Engine:** the approval route is built by an automatic step. Flowable receives the finished list and creates one task per person. This is why the route can differ for every requisition without changing the process.
- **Higher award:** if a sourcing event ends above the approved amount, a new round of approvals starts.
