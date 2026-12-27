# Audit and approval

As of 27 December 2026. This document answers two questions: how is a purchase approved by PROJ_CODE, and how does the system ensure auditability, traceability and immutability? The rules in full are in [Processes and roles](04-processes-and-roles.md) and [AI and event log](08-ai-and-event-log.md).

## Approval by PROJ_CODE

The approval route is built for each requisition. It does not follow the reporting line of the department.

1. **Choice of the route:** every requisition carries a DPTMT_CODE. If a PROJ_CODE is added, the requester chooses who approves: the reporting line of the department or the project. In an ENT where PROJ_CODE is mandatory, the approval still follows the department unless the requester chooses the project.
2. **Level 1:** the project owner approves. If the owner is the requester, the manager above the owner takes this place.
3. **Chosen approvers:** the requester adds people from the list of possible approvers of the project (`project_approver`). They may work in any ENT. The system refuses anybody else.
4. **Levels 2 and 3:** the managers above the project owner join above EUR 25,000 and above EUR 100,000 net.
5. **Budget:** the budget of the project is checked. If it is exceeded and the budget allows an overrun, the controller of the ENT approves too.
6. **Shared cost:** if a line is split between projects, the owners of the other projects agree too.

The safeguards are the same as for DPTMT_CODE. Requesters never approve their own purchase, a substitute never fills two places, and approvers decide one after the other.

### Example: test case S11

Jonas in Germany requests developer days for EUR 33,000 on project P-ATLAS.

| Order | Approver | Why |
| --- | --- | --- |
| 1 | Isabelle | Project owner, level 1 |
| 2 | Karl | Chosen, technical, Germany |
| 3 | Karen | Chosen, business, North America |
| 4 | Luc | Chosen, finance |
| 5 | Philippe | Manager above the project owner, level 2 because of the amount |

### Decided by COMP

| Rule | Consequence |
| --- | --- |
| Up to EUR 25,000 the project owner may be the only approver | The direct manager of the requester does not take part, and the requester may choose further approvers but need not. This is the exception to decision 4, "direct manager for every purchase" |
| The requester must not be the project owner | If the owner buys, the manager above the owner decides at level 1. |

This is [decision 20](10-roadmap.md#decisions-by-comp) of 27 December 2026. Automated tests cover both rules.

## Auditability, traceability and immutability

| Goal | In plain words | Technically |
| --- | --- | --- |
| **Traceability** | Every purchase has one file number, from the request to the payment voucher | One transaction number links all documents. Each log entry holds time, person, role, action, document and process step |
| **Auditability** | An auditor sees who did what and under which rule, and that nobody approved their own purchase | Forbidden combinations of roles are blocked and the attempt is logged. Rules carry validity dates. The database role `p2p_audit` reads everything and changes nothing |
| **Immutability** | The logbook is written in ink. Each page carries a fingerprint of the page before, so a changed page no longer fits | The database refuses changes to log entries, postings and receipts. Posted and refused invoices are frozen, corrections need a new document |

### How the log protects itself

| Step | In plain words | Technically |
| --- | --- | --- |
| Chain | Every page refers to the page before | Each entry gets a SHA-256 fingerprint of its content and of the previous fingerprint. A lock keeps the order when two people write at the same time |
| Hourly seal | A wax seal on the bundle of pages of the closed hours | One combined fingerprint (Merkle root) covers all entries since the last seal. It also exposes a chain that was recalculated completely |
| Check | Somebody counts and compares the pages again and again | New entries are checked every hour, the whole log with all seals once a day. An altered log is not sealed, and supervision gets a finding |
| Privacy | The logbook shows code names. Remarks lie in a separate folder | The log holds pseudonyms from HRTB and only the fingerprint of typed texts. The texts can be deleted after ten years, and the chain stays valid |

### What is not there yet

| Gap | Effect |
| --- | --- |
| Outside timestamp ([issue 9](https://github.com/syrom/P2P-concept/issues/9)) | An administrator who rewrites the log and all seals would not be noticed |
| Live copy of the log to audit storage | Deleting the latest entries cannot be proven before the next hourly seal |
| Locked storage for originals and seals | Specified, not built |
| Database locks in the running prototype | They are tested on PostgreSQL. The prototype itself runs on DuckDB without them |
| Real sign-in ([issue 18](https://github.com/syrom/P2P-concept/issues/18)) | In the prototype anybody can choose any person |

The system makes changes difficult and mostly detectable, not impossible. The log proves who entered something, not that it was true. The checks of approvals, receipts and invoices serve that purpose.

**Try it:** in the prototype, sign in as Nadia Fournier and open **Audit and controls**. Change an entry secretly and run the check. The system names the entry.
