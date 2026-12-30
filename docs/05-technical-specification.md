# Technical specification and operation

## The whole in one picture

![Technical setup](diagrams/architecture.svg)

The business logic is one Python service, not many small ones. This keeps a purchase, its budget movement and its log entry in one database transaction. Only parts with a different nature run separately: Flowable, the AI models and the storage for originals.

## Components

| Component | Choice | Task | Note |
| --- | --- | --- | --- |
| Service | Python, FastAPI | Rules, API, web pages | Modules: buying, contracts, invoices, tax, budget, audit |
| Workers | Python, same code | Flowable tasks, interfaces, daily controls, hourly seal | Can run several times in parallel |
| Processes and rules | Flowable 8.0.0 ([release](https://github.com/flowable/flowable-engine/releases/tag/flowable-8.0.0)) | Runs BPMN and DMN, timers, tasks | Needs Java 17 or later ([Flowable](https://www.flowable.com/open-source/docs/oss-introduction)) |
| Database | PostgreSQL 19 ([versions](https://www.postgresql.org/support/versioning/)) | Business data, event log, outbox | Flowable gets its own database on the same cluster |
| Database operation | CloudNativePG 1.31 ([releases](https://cloudnative-pg.io/releases/)) | Failover, backup | On Kubernetes. A managed PostgreSQL works too, with the checks below |
| Sign-in | Keycloak 26.8 ([release](https://www.keycloak.org/2026/12/keycloak-2684-released)) | Single sign-on with COMP's directory | Passes roles and ENTs in the token |
| Originals | S3 storage with object lock, for example Ceph ([Red Hat](https://docs.redhat.com/en/documentation/red_hat_ceph_storage/6/html/object_gateway_guide/administration)) | Invoices, contracts, hourly seals | Not MinIO: its repository was archived in April 2026 ([GitHub](https://github.com/minio/minio)) |
| AI | Gateway with an OpenAI-compatible interface, vLLM on own GPUs or cloud | Drafts and suggestions | See [AI and event log](08-ai-and-event-log.md) |
| Monitoring | OpenTelemetry, Prometheus, Grafana | Metrics, traces, alerts | Replaces the missing Flowable dashboard |

**No message broker.** Outgoing messages are written to the table `outbound_message` in the same transaction as the document. A worker sends them and reads the answer: confirmed with a voucher number, or refused with an error text. A refused message waits for an accountant ([Integrations](06-integrations.md#errors)). The expected volume does not need Kafka.

## How one invoice runs through the system

```mermaid
sequenceDiagram
  participant E as E-invoicing platform
  participant S as P2P service
  participant D as PostgreSQL
  participant F as Flowable
  participant W as Worker
  participant P as PSFT
  E->>S: Invoice file
  S->>D: Original, fingerprint, event and start command in one transaction
  W->>F: Start invoice_to_voucher
  Note over S,F: The steps below run one by one: read, tax, match
  F->>W: Task: tax, match, checks
  W->>D: Taxes, exceptions, events, step result
  W->>F: Result
  alt Exception
    F->>S: Work item for purchaser or accountant
    S->>F: Decision with reason
  end
  F->>W: Task: post and hand over
  W->>D: Posting, budget, outbox in one transaction
  W->>P: Load voucher with unique key
  P-->>W: Voucher number
  W->>D: Message confirmed
```

## States

```mermaid
stateDiagram-v2
  state Requisition {
    [*] --> SUBMITTED
    SUBMITTED --> PENDING_APPROVAL
    SUBMITTED --> BUDGET_BLOCKED
    PENDING_APPROVAL --> REJECTED
    PENDING_APPROVAL --> SENT_BACK: approver asks for a change
    PENDING_APPROVAL --> WITHDRAWN: also from SOURCING and APPROVED
    PENDING_APPROVAL --> SOURCING
    SOURCING --> AWARDED
    AWARDED --> SUBMITTED: award above approval
    AWARDED --> APPROVED
    PENDING_APPROVAL --> APPROVED
    PENDING_APPROVAL --> ORDERING: catalogue
    APPROVED --> ORDERING
    ORDERING --> ORDERED
  }
  state Contract {
    [*] --> DRAFT
    DRAFT --> ACTIVE: approved
    ACTIVE --> ENDED: last instalment posted
    DRAFT --> ENDED: not approved, or a change taken over
    ACTIVE --> TERMINATED: ended early, nothing left to pay
  }
  state Order {
    [*] --> SENT
    SENT --> PARTLY_RECEIVED
    SENT --> RECEIVED
    PARTLY_RECEIVED --> RECEIVED
    SENT --> CLOSED: rest not needed
    PARTLY_RECEIVED --> CLOSED: rest not needed
  }
  state Page {
    [*] --> RECEIVED
    RECEIVED --> OPEN: values proposed
    OPEN --> CONFIRMED: accountant, an invoice is created
    OPEN --> RETURNED: back to the supplier
  }
  state Invoice {
    [*] --> RECEIVED
    [*] --> TO_CONFIRM: contract by use
    TO_CONFIRM --> RECEIVED: owner confirms or objects
    RECEIVED --> RELEASED: all checks passed, small amount
    RECEIVED --> READY: all checks passed
    RECEIVED --> EXCEPTION
    EXCEPTION --> READY: accepted
    EXCEPTION --> REFUSED
    READY --> RELEASED: accountant
    RELEASED --> POSTED
  }
```

## Rules for Flowable

- **PostgreSQL is the truth.** Flowable knows which step is next. It holds only keys such as `txn_id`, the approver list and the result of a step. The approvers appear there with their personnel number, so its history needs a deletion period of its own. Amounts and documents stay in the P2P tables.
- **Commands wait in the database.** A decision and its message to Flowable (`process_command`) are stored in one transaction. The worker sends it afterwards. If Flowable is down, nothing is lost: the decision is saved and the next steps follow when it is back.
- **Tasks can repeat.** A worker may receive a task twice. The result of every task is stored with its job number (`process_step`), so a repeat returns the stored result and has no second effect.
- **Approvals can change hands.** When an absence starts or ends, the rules decide again who takes the open steps. The command `ASSIGN` gives the open task to that person and updates the approver list for the tasks that follow. The number of steps never changes.
- **Ending early.** Withdrawing, closing and terminating cancel the waiting process and start the process `early_end`, which releases the budget. The command `CANCEL` waits in the database like every other command. A changed requisition is a new purchase with a process of its own that points to the old one.
- **One instalment at a time.** A contract waits for the due date and then for the invoice. An early invoice brings the date forward. A second one, while the first is open, needs a decision by a purchaser. A correction of a past period never uses up an instalment.
- **One set of files.** The prototype follows the same BPMN files in its built-in mode. A test plays all cases both ways and compares every step.
- **Asynchronous executor must be on.** A finished external task only queues the next step. Without the executor, processes stand still.
- **Versions.** A new process version applies to new purchases. Running ones finish on their old version, except when a legal change requires migration.
- **Drift check.** The daily control run compares the open steps in Flowable with those of the documents and raises the finding "Process out of step" when they differ. It waits one second before it reads Flowable and leaves purchases that moved in the meantime for the next run, so that a step in progress does not look lost.
- **Failed steps.** After three failed attempts the job stops and supervision gets the finding "Process step failed".

## API

FastAPI publishes the complete interface description under `/docs`. The paths of the prototype:

| Path in the prototype | Purpose |
| --- | --- |
| `POST /api/requisitions/preview`, `POST /api/requisitions` | Check and submit a requisition |
| `GET /api/meta` | People to choose from and master data: entities, sites, projects, suppliers, categories, accounts, tax rules, policies |
| `GET /api/work` | What waits for me, late steps of my staff, contracts whose notice date is near |
| `GET /api/txns` | List of purchases |
| `GET /api/txns/{txn}`, `POST /api/txns/{txn}/do` | One purchase with all documents; perform the next action, send back, withdraw, close an order, terminate a contract |
| `GET` and `POST /api/delegations`, `POST /api/delegations/{id}/answer` and `/end` | See and name substitutes, accept or decline, end early |
| `POST /api/invoices/import`, `GET /api/invoices/{inv}/original` | Read an e-invoice (UBL, CII, PDF with embedded XML) or take in a PDF, scan or photo (accountants only); return the original (accountants of the entity and supervision, the same rule as for pages) |
| `GET /api/readings/{id}`, `/page/{n}.png`, `/original`, `POST /api/readings/{id}/check` | Proposed values of a page, its picture, the file; confirm or return |
| `POST /api/catalogues/{cat}/sync` and `/items`, `POST /api/changes/{change}` | Fetch vendor prices, add an article by hand, decide on changes |
| `GET /api/budgets`, `/api/contracts`, `/api/finance`, `/api/controls` | Overviews |
| `POST /api/contracts/{contract}/ceiling`, `POST /api/index-values` | Request a higher maximum, record a published index value |
| `POST /api/controls/commands/{seq}/retry` | Send a failed message to Flowable again |
| `POST /api/controls/run`, `POST /api/controls/alerts/{id}` | Run the daily controls now, close a finding with a conclusion |
| `POST /api/ai/intake` | Turn a sentence into a draft |
| `GET /api/process/{id}.svg` | Process diagram with the current step |
| `GET /health` | Is the service running |
| `GET /api/scenarios`, `POST /api/scenarios/{code}/start`, `POST /api/txns/{txn}/advance`, `POST /api/controls/tamper`, `POST /api/reset` | Demo only: test cases, next step for the right person, secret change of a log entry, new demo data. They exist only with the setting `P2P_DEMO=1`, as do the supplier's actions in `/do`. A test proves that they are gone without it |

**Repeated requests.** The page gives every writing request a random key in the header `Idempotency-Key`. The key is stored in the same transaction as the change (`request_key`). A second click, or a repetition after a lost connection, gets the first answer and changes nothing. A refused request does not use up its key. Keys are kept for one day.

**Target, not in the prototype:** version in the path, token from Keycloak, the key required and not only accepted, errors as `application/problem+json`. The prototype sends the person in the header `X-Persona`. This is not a security feature.

## Languages

- The program texts are English. `prototype/static/fr.json` holds the French text for each, with `{}` for values. All texts pass through one function (`i18n.js`), also the messages of the server.
- A test collects every text in the code, the process files and the test cases. It fails if a French text is missing, so a new screen cannot go live half translated.
- Numbers and dates follow the language. Process diagrams are drawn in both languages.
- The prototype keeps the chosen language in the page address. In production, it is a personal setting, and HRTB delivers the first value. For Québec it is French.
- Not translated: names, article and category names, job titles, local accounts, comments, and the log itself. The log keeps one language as evidence, its screen shows the fixed terms in French. French names for articles, categories and accounts must come from the master data.
- A further language needs one more file of the same kind.

## Security

| Layer | Measure |
| --- | --- |
| Sign-in | Single sign-on with a second factor. Approval of high amounts asks for it again |
| Roles | A role is always bound to an ENT, for example purchaser for FR01 |
| Segregation of duties | Checked in Python and, for approving, ordering, confirming receipts, releasing an invoice (also after typed values) and substitutes, again by database triggers |
| Database | The application role cannot delete or change the structure and cannot write to the event log directly. Roles, limits, tax rules and other master data are read only for it |
| Reading and writing | Row-level security on every document table, see below |
| Files | Size limit, XML parser without external entities. Virus scan: target, not in the prototype |
| Secrets | In a vault, never in code. Interfaces use certificates |
| Transport and storage | TLS everywhere, encrypted disks and backups |
| Administrators | Named accounts, time-limited rights, sessions recorded |

### Who sees which rows

The service tells the database only who is signed in. The database derives the rest from the roles and documents, so a mistake in a web page cannot show too much. The rules are one table in [`postgres_hardening.sql`](../db/postgres_hardening.sql).

| Person | Sees | Changes |
| --- | --- | --- |
| Requester | Own purchases with order, receipt, invoice and history | Own requisitions and receipts |
| Approver, from any ENT | Only the requisition to approve with its lines, route and sourcing status. For a long-term contract also its terms and instalments. Not the order, the invoice, the offers or other purchases | The approval |
| Purchaser, accountant | Everything in the ENTs of the role | Documents in these ENTs. Messages to PSFT and KYRIBA can only be queued or queued again, voucher numbers and payment status only be read. Accountants also add index values |
| Supervision | Everything in its ENTs, all findings and hourly seals | Only findings |
| Department manager, project owner | The own budget and its movements | |
| Substitute for receipts | The purchases of the absent requester during the period, except those they approve. Afterwards only purchases whose receipt they confirmed | Receipts |
| Everybody | Catalogue, framework contracts, master data, index values, all substitutions | Substitutes for themselves and their direct staff |
| Nobody signed in, or a person who has left | No documents | |

Two further database roles exist: `p2p_worker` for automatic steps and master data, and `p2p_audit`, which reads everything and changes nothing. A cancelled approval step gives no access. Whether an open document may change is checked in Python. Closed documents are frozen by the database itself, also for the worker.

### Who wrote an entry

A signed-in person writes to the event log only through `append_my_event()`. The database takes the actor from the sign-in and refuses a role the person does not hold. Only the worker may name another actor. Persons cannot read the list of pseudonyms. `p2p_person()` gives the name for a pseudonym they have met in an entry.

## Availability

COMP requires more than 97.5 % (30 December 2026), at most 219 hours of downtime per year. Both alternatives in [IT setup](12-it-setup.md#availability) are expected to stay above 99 %, as the first brief asked.

| Part | Setup | If it fails |
| --- | --- | --- |
| P2P service, workers | At least two instances each | Others take over |
| Flowable | Two instances, one database | Others take over. Open tasks stay in the database |
| PostgreSQL | One primary, two copies in separate fire zones, one synchronous | Automatic failover |
| Object storage | Several copies | Continues |
| AI | Optional | People type the requisition themselves |
| PSFT, KYRIBA | Outbox | Messages wait and are sent later. Users continue |

| Target | Proposed value |
| --- | --- |
| Availability | Required: more than 97.5 %. Expected: 99.5 % in the cloud, 99.2 % on premises |
| Data loss at most | 0 inside the site. After loss of the site 5 minutes on premises, 15 minutes in the cloud |
| Restart after loss of the site | 4 hours on premises, 24 hours in the cloud |
| Page response, 95 % of calls | Below 1 second |

Except for the required availability these are proposals, not decided values. COMP has to confirm them, and a load test must show that they can be reached.

## Sizing

Planning load, estimated from the volumes per ENT in the [roadmap](10-roadmap.md): 250,000 invoices, 120,000 requisitions and about 4 million log entries per year. This is around 1,000 invoices per working day.

Peak: 3,500 users active at the same time. The calculation, the storage and the servers for both alternatives are in [IT setup](12-it-setup.md#sizing).

| Part | Start value per instance | Instances |
| --- | --- | --- |
| P2P service | 2 CPU, 4 GB | 4, at the peak 14 |
| Workers | 2 CPU, 4 GB | 2 |
| Workers for text recognition | 2 CPU, 4 GB | 1, at the peak 2 |
| Flowable | 2 CPU, 4 GB | 2 |
| PostgreSQL | 8 CPU, 32 GB, 500 GB SSD | 3 |
| Keycloak | 2 CPU, 2 GB | 2 |

All ENTs share one installation. For the group's data volume, one cluster is enough. Only the event log is written one entry after the other, to keep the chain intact. On a small machine it took about 3,900 to 5,600 entries per second, the peak needs about 23 ([measurement](12-it-setup.md#database)). The load test has to confirm this on the real setup.

**Text recognition.** A scanned page took 4 to 10 seconds in our [measurement](02-framework-evaluation.md#text-recognition). If half of the 1,000 invoices per day were scans with two pages, this would be 1,000 pages or at most 3 hours of computing time. It needs workers of its own, so that it never slows down the web pages. The share of scans is an assumption.

## Operation

| Task | How often | Action |
| --- | --- | --- |
| Backup | Continuous log archiving, full copy daily | Kept in a second site, protected against deletion |
| Restore test | Quarterly | Restore, run `verify_event_log()` and `verify_seals()`, compare the last seal with its copy outside the database |
| Release | As needed | Pull request, tests, migration, rolling update. No change to a running process version |
| Database changes | With a release | Versioned migrations. The prototype's `core.sql` becomes the first one |
| Tax rules, limits, policies | As needed | Changed as dated data by one person, released by a second |
| Access review | Quarterly | Supervision compares roles with HRTB |

| Alert | Meaning | First action |
| --- | --- | --- |
| Event log altered | Fingerprint or seal does not match | Do not repair. Freeze access, inform internal audit, compare with the sealed copy |
| Message open for more than 30 minutes | PSFT or KYRIBA not reachable or data refused | Read the error, correct the master data in PSFT, send again. The key prevents double vouchers |
| Process step failed | A step could not finish after three attempts | Read the exception, fix, restart the job |
| Database copy behind | Risk at failover | Check disk and network |
| E-invoicing platform silent | No invoices for one working day | Check the connection, contact the platform |

## Tests done so far

GitHub runs these suites for every pull request. The current numbers are in the [latest runs](https://github.com/syrom/P2P-concept/actions).

| Test | Result |
| --- | --- |
| BPMN and DMN files on the Flowable 8.0.0 engine | Passed |
| Business rules driven by a Flowable 8.0.0 server: all cases equal to the built-in mode, early and second contract invoice, substitutes for running approvals, lost process, broken connections | Passed |
| SQL model, triggers, reading and writing rights of every person, full demo data on PostgreSQL 19 | Passed |
| Prototype functions | Passed, see [Test cases](09-test-cases.md) |
| Load, failover, penetration, real PSFT load | Not done. They need COMP's environment |

## If a managed PostgreSQL is used

This is the case in the cloud alternative of [IT setup](12-it-setup.md). The scripts and database tests ran on PostgreSQL 18.7 too, and the scripts install without superuser rights. Check four points for the chosen service: it offers a tested version, triggers and row-level security work without superuser rights, administrators of the provider cannot change the log unnoticed (the hourly timestamp will prove this), and the data location fits [Compliance](07-compliance.md).
