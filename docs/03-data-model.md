# Data model

Generated from [`db/core.sql`](../db/core.sql) by `tools/build_docs.py`. Change the SQL, not this file.

The model has 58 tables in 8 domains. The same SQL runs on PostgreSQL (target) and DuckDB (prototype). An automated test loads all prototype data into PostgreSQL with every foreign key and check active.

## The whole in one picture

One purchase is one transaction (`txn`). All its documents, postings and log entries carry this number, so audit can follow it from the first request to the PSFT voucher.

```mermaid
erDiagram
  ENT ||--o{ TXN : "buys"
  PERSON ||--o{ REQUISITION : "requests"
  TXN ||--o{ REQUISITION : "starts with"
  BUDGET ||--o{ COMMITMENT : "charged by"
  REQUISITION ||--o{ APPROVAL_STEP : "needs"
  REQUISITION ||--o{ COST_SHARE : "may be split by"
  REQUISITION ||--o{ RFQ : "may need"
  CONTRACT ||--o{ CATALOGUE : "opens"
  CONTRACT ||--o{ CONTRACT_SCHEDULE : "plans"
  PRICE_INDEX ||--o{ INDEX_VALUE : "has"
  PRICE_INDEX ||--o{ CONTRACT : "adjusts"
  CONTRACT ||--o{ REQUISITION : "covers"
  REQUISITION ||--o{ PURCHASE_ORDER : "becomes"
  PURCHASE_ORDER ||--o{ RECEIPT : "confirmed by"
  PURCHASE_ORDER ||--o{ INVOICE : "billed by"
  CONTRACT ||--o{ INVOICE : "billed by"
  INVOICE ||--o{ INVOICE_TAX : "taxed per line"
  INVOICE ||--o{ POSTING_LINE : "posted as"
  INVOICE ||--o{ ASSET_CANDIDATE : "may create"
  INVOICE ||--o{ OUTBOUND_MESSAGE : "handed over by"
  TXN ||--o{ EVENT_LOG : "recorded in"
  GROUP_ACCT ||--o{ LOCAL_ACCT : "has 1..n"
  LOCAL_ACCT ||--o{ POSTING_LINE : "used in"
```

## Design rules

- **Append-only facts.** Event log, budget movements, receipts, taxes and postings are only added, never changed. PostgreSQL triggers block changes, even for the application.
- **Closed documents stay closed.** A posted or refused invoice is frozen with its lines, taxes, exceptions and postings. A decided requisition, a decided approval and a sent order are frozen too, except for the state and the received and invoiced quantities. Corrections are new documents that point to the old one.
- **Two accounts on every line.** `group_acct` and `local_acct` are stored together. One group account has one or more local accounts per ENT.
- **Tax per line and component.** `invoice_tax` holds one row per invoice line and tax type, so one invoice can mix rates and mechanisms.
- **Dated rules.** Tax rules, approval levels, exchange rates and substitutes have dates. Several periods can stand side by side, and old documents keep the rule that applied then.
- **Masters stay where they are.** PSFT owns suppliers and accounts, HRTB owns people and hierarchy. This system keeps read-only copies.
- **Access by person.** Row-level security on every document table: purchasers and accountants see their ENTs, requesters their own purchases, approvers only what they approve. See [Technical specification](05-technical-specification.md#who-sees-which-rows).

## Organisation and reference data

Reference data is linked from every other domain, so the diagram shows only the links inside this domain.

```mermaid
erDiagram
  direction LR
  ENT ||--o{ LOCAL_ACCT : ""
  GROUP_ACCT ||--o{ LOCAL_ACCT : ""
  ENT ||--o{ SITE : ""
  ENT ||--o{ PERSON : ""
  PERSON ||--o{ PERSON : ""
  ENT ||--o{ ROLE_ASSIGNMENT : ""
  PERSON ||--o{ ROLE_ASSIGNMENT : ""
  ENT ||--o{ DPTMT : ""
  PERSON ||--o{ DPTMT : ""
  PERSON ||--o{ PROJECT : ""
  PERSON ||--o{ PROJECT_APPROVER : ""
  PROJECT ||--o{ PROJECT_APPROVER : ""
  ENT ||--o{ APPROVAL_LEVEL : ""
  PERSON ||--o{ DELEGATION : ""
  GROUP_ACCT ||--o{ CATEGORY : ""
  GROUP_ACCT ||--o{ POSTING_RULE : ""
  ENT {
    string ent_code PK
  }
  GROUP_ACCT {
    string group_acct PK
  }
  LOCAL_ACCT {
    string ent_code PK, FK
    string local_acct PK
    string group_acct FK
  }
  SITE {
    string site_id PK
    string ent_code FK
  }
  PERSON {
    string person_id PK
    string ent_code FK
    string manager_id FK
  }
  ROLE_ASSIGNMENT {
    string person_id PK, FK
    string role PK
    string ent_code PK, FK
  }
  DPTMT {
    string dptmt_code PK
    string ent_code FK
    string manager_id FK
  }
  PROJECT {
    string proj_code PK
    string owner_id FK
  }
  PROJECT_APPROVER {
    string proj_code PK, FK
    string person_id PK, FK
  }
  APPROVAL_LEVEL {
    string ent_code PK, FK
    int level PK
    date valid_from PK
  }
  DELEGATION {
    string delegation_id PK
    string delegator_id FK
    string delegate_id FK
    string named_by FK
  }
  FX_RATE {
    string currency PK
    date rate_date PK
  }
  SUPPLIER {
    string supplier_id PK
  }
  CATEGORY {
    string category_code PK
    string group_acct FK
  }
  TAX_RULE {
    string rule_id PK
  }
  POSTING_RULE {
    string rule_id PK
    string group_acct FK
  }
  POLICY {
    string policy_key PK
  }
```

### `ent`

Legal entity (ENT) running its own books in PSFT.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `ent_code` | VARCHAR | PK | Entity code |
| `name` | VARCHAR |  | Legal name |
| `is_mother` | BOOLEAN |  | True for MOTHER |
| `country` | VARCHAR |  | ISO 3166 country |
| `state_province` | VARCHAR, optional |  | State or province, needed for US and Canadian tax |
| `tax_regime` | VARCHAR |  | Tax family. Values: `EU_VAT`, `CA_GST`, `US_SALES`, `OTHER_VAT` |
| `currency` | VARCHAR |  | Functional currency |
| `proj_code_mandatory` | BOOLEAN |  | PROJ_CODE required on every requisition of this ENT |
| `psft_business_unit` | VARCHAR |  | PSFT business unit |
| `tax_id` | VARCHAR, optional |  | VAT ID, GST number or EIN printed as buyer on invoices |

### `group_acct`

GROUP_ACCTS, the group IFRS chart of accounts.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `group_acct` | VARCHAR | PK | Group account number |
| `name` | VARCHAR |  | Account name |
| `acct_type` | VARCHAR |  | Use in P2P postings. Values: `EXPENSE`, `ASSET`, `PAYABLE`, `TAX`, `PREPAID`, `CLEARING` |

### `local_acct`

LOCAL_ACCTS, local GAAP accounts; one group account has 1..n local accounts per ENT.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `ent_code` | VARCHAR | PK, FK to `ent` | Entity |
| `local_acct` | VARCHAR | PK | Local account number |
| `name` | VARCHAR |  | Local account name |
| `group_acct` | VARCHAR | FK to `group_acct` | Parent group account |
| `is_default` | BOOLEAN |  | Proposed when the group account is chosen |

### `site`

Delivery addresses of the entities, replicated from the PSFT location table.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `site_id` | VARCHAR | PK | Delivery address |
| `ent_code` | VARCHAR | FK to `ent` | Entity |
| `name` | VARCHAR |  | Short name |
| `address` | VARCHAR |  | Postal address printed on the order |
| `country` | VARCHAR |  | ISO 3166 country |
| `region` | VARCHAR, optional |  | State or province, needed for US and Canadian tax |
| `is_default` | BOOLEAN |  | Proposed for new requisitions |
| `active` | BOOLEAN |  | Usable for new requisitions |

### `person`

Employee, replicated from HRTB.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `person_id` | VARCHAR | PK | HRTB employee ID |
| `name` | VARCHAR |  | Display name |
| `ent_code` | VARCHAR | FK to `ent` | Employing entity |
| `dptmt_code` | VARCHAR |  | Home department |
| `manager_id` | VARCHAR, optional | FK to `person` | Direct manager |
| `job_title` | VARCHAR |  | Job title |
| `active` | BOOLEAN |  | False after leaving |
| `log_id` | VARCHAR |  | Pseudonym from HRTB for the event log. It never changes and is never given to another person |

### `role_assignment`

P2P roles held by a person, per entity.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `person_id` | VARCHAR | PK, FK to `person` | Person |
| `role` | VARCHAR | PK | Role. One CONTROLLER per entity decides on purchases above budget, one SECOND_APPROVER on those of the top manager. Values: `REQUESTER`, `PURCHASER`, `APPROVER`, `ACCOUNTANT`, `SUPERVISOR`, `CONTROLLER`, `SECOND_APPROVER` |
| `ent_code` | VARCHAR | PK, FK to `ent` | Entity in which the role may be used |

### `dptmt`

Department (DPTMT_CODE), replicated from HRTB.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `dptmt_code` | VARCHAR | PK | Department code |
| `name` | VARCHAR |  | Name |
| `ent_code` | VARCHAR | FK to `ent` | Entity |
| `manager_id` | VARCHAR | FK to `person` | Responsible manager |

### `project`

Project (PROJ_CODE), may span several ENTs.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `proj_code` | VARCHAR | PK | Project code |
| `name` | VARCHAR |  | Name |
| `owner_id` | VARCHAR | FK to `person` | Accountable owner, always in the approval route |
| `active` | BOOLEAN |  | Open for new requisitions |

### `project_approver`

People who may be chosen as approvers for a project at run time.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `proj_code` | VARCHAR | PK, FK to `project` | Project |
| `person_id` | VARCHAR | PK, FK to `person` | Candidate approver, any ENT |
| `responsibility` | VARCHAR |  | Area covered, for example technical or finance |

### `approval_level`

Amounts from which further managers up the reporting line must approve.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `ent_code` | VARCHAR | PK, FK to `ent` | Entity that buys |
| `level` | INTEGER | PK | 1 is the direct manager, 2 the next manager up, and so on |
| `above_eur` | DECIMAL(18,2) |  | Needed when the net total in EUR is higher than this |
| `valid_from` | DATE | PK | Start of validity |
| `valid_to` | DATE, optional |  | End of validity |

### `delegation`

Time-boxed substitute for approvals or receipts.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `delegation_id` | VARCHAR | PK | Substitution |
| `task` | VARCHAR |  | What the substitute does. Values: `APPROVAL`, `RECEIPT` |
| `delegator_id` | VARCHAR | FK to `person` | Absent person |
| `delegate_id` | VARCHAR | FK to `person` | Substitute |
| `valid_from` | DATE |  | First day |
| `valid_to` | DATE |  | Last day |
| `named_by` | VARCHAR | FK to `person` | Absent person or direct manager |
| `status` | VARCHAR |  | ACTIVE applies within the period only. Values: `PROPOSED`, `ACCEPTED`, `ACTIVE`, `DECLINED`, `ENDED` |
| `created_at` | TIMESTAMP |  | Named |
| `changed_at` | TIMESTAMP |  | Last change of state |

### `fx_rate`

Reference exchange rates used for limits and budgets.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `currency` | VARCHAR | PK | Currency |
| `rate_date` | DATE | PK | Rate date |
| `eur_per_unit` | DECIMAL(18,8) |  | EUR for one unit of currency |

### `supplier`

Read-only copy of the PSFT supplier master.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `supplier_id` | VARCHAR | PK | PSFT supplier ID |
| `name` | VARCHAR |  | Legal name |
| `country` | VARCHAR |  | Country |
| `state_province` | VARCHAR, optional |  | State or province |
| `tax_id` | VARCHAR, optional |  | VAT ID, GST number or EIN |
| `iban` | VARCHAR, optional |  | Bank account on the PSFT master, read only |
| `currency` | VARCHAR |  | Order currency |
| `payment_terms_days` | INTEGER |  | Agreed payment term |
| `order_channel` | VARCHAR |  | How orders are sent. Values: `CXML`, `PEPPOL`, `EMAIL` |
| `charges_us_tax` | BOOLEAN |  | Supplier collects US sales tax in the ship-to state |
| `active` | BOOLEAN |  | Usable for new orders |

### `category`

Purchase category with its default accounting and tax treatment.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `category_code` | VARCHAR | PK | Category |
| `name` | VARCHAR |  | Name |
| `supply_type` | VARCHAR |  | Goods or services. Values: `GOODS`, `SERVICES` |
| `treatment` | VARCHAR |  | Direct P&L, capitalised or deferred. Values: `EXPENSE`, `ASSET`, `PREPAID` |
| `group_acct` | VARCHAR | FK to `group_acct` | Default group account |
| `tax_category` | VARCHAR |  | Key into tax_rule |
| `place_of_supply` | VARCHAR |  | Where the supply takes place for tax: at the delivery address or at the seat of the entity. Values: `SITE`, `ENTITY` |
| `asset_class` | VARCHAR, optional |  | PSFT asset profile when capitalised |
| `useful_life_months` | INTEGER, optional |  | Depreciation period proposed to PSFT |
| `keywords` | VARCHAR, optional |  | Search terms for guided buying |

### `tax_rule`

Dated tax determination table. The key is the place; the rows of the most specific key apply, one per tax component.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `rule_id` | VARCHAR | PK | Rule |
| `place_country` | VARCHAR |  | Country where the supply takes place |
| `place_region` | VARCHAR |  | State or province where the supply takes place, * for any |
| `supplier_from` | VARCHAR |  | Country of the supplier, EU for another member state, OTHER for any other foreign country, * for any |
| `supplier_region` | VARCHAR |  | State or province of the supplier, * for any |
| `supply_type` | VARCHAR |  | Goods or services, * for both. Values: `GOODS`, `SERVICES`, `*` |
| `tax_category` | VARCHAR |  | Category key |
| `component` | VARCHAR |  | Tax in the invoice line. GST is also the name in Singapore. Values: `VAT`, `GST`, `QST`, `HST`, `SALES` |
| `tax_code` | VARCHAR |  | PSFT tax code |
| `treatment` | VARCHAR |  | Tax mechanism. Values: `INPUT`, `REVERSE_CHARGE`, `ACQUISITION`, `IMPORT`, `EXEMPT`, `SALES_TAX` |
| `rate` | DECIMAL(9,5) |  | Rate in percent |
| `recoverable_pct` | DECIMAL(9,5) |  | Share recoverable |
| `legal_ref` | VARCHAR |  | Legal basis shown to the accountant |
| `valid_from` | DATE |  | Start of validity |
| `valid_to` | DATE, optional |  | End of validity |

### `posting_rule`

Account determination; the row with the most conditions wins, * means any.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `rule_id` | VARCHAR | PK | Rule |
| `purpose` | VARCHAR |  | What is posted. Values: `ADVANCE`, `LOW_VALUE`, `PREPAID`, `ROUNDING`, `TAX_RECOVERABLE`, `TAX_DUE`, `PAYABLE` |
| `ent_code` | VARCHAR |  | Entity |
| `line_kind` | VARCHAR |  | Fixed asset or expense. Values: `ASSET`, `EXPENSE`, `*` |
| `tax_code` | VARCHAR |  | Tax code |
| `treatment` | VARCHAR |  | Tax mechanism |
| `payment_type` | VARCHAR |  | Payment type |
| `group_acct` | VARCHAR | FK to `group_acct` | Group account |
| `local_acct` | VARCHAR |  | Local account, * for the default of the group account in the entity |

### `policy`

Company rules that change without a software release.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `policy_key` | VARCHAR | PK | Rule name |
| `num_value` | DECIMAL(18,4) |  | Value |
| `description` | VARCHAR |  | Meaning and unit |

## Budget and commitments

```mermaid
erDiagram
  BUDGET ||--o{ COMMITMENT : ""
  BUDGET {
    string budget_id PK
    string ent_code FK
  }
  COMMITMENT {
    string commitment_id PK
    string budget_id FK
  }
```

### `budget`

Annual budget per department or project.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `budget_id` | VARCHAR | PK | Budget |
| `ent_code` | VARCHAR | FK to `ent` | Entity holding the budget |
| `dimension` | VARCHAR |  | Budget dimension. Values: `DPTMT`, `PROJ` |
| `code` | VARCHAR |  | DPTMT_CODE or PROJ_CODE |
| `fiscal_year` | INTEGER |  | Year |
| `amount_eur` | DECIMAL(18,2) |  | Approved budget |
| `overrun_policy` | VARCHAR |  | Extra approval or hard stop. Values: `OVERRIDE`, `BLOCK` |

### `commitment`

Append-only budget movements; the balance per kind is the sum of its rows.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `commitment_id` | VARCHAR | PK | Movement |
| `budget_id` | VARCHAR | FK to `budget` | Budget charged |
| `kind` | VARCHAR |  | Requested, ordered or invoiced. Values: `PRE_ENCUMBRANCE`, `ENCUMBRANCE`, `ACTUAL` |
| `doc_type` | VARCHAR |  | Source document type |
| `doc_id` | VARCHAR |  | Source document |
| `amount_eur` | DECIMAL(18,2) |  | Signed amount |
| `created_at` | TIMESTAMP |  | Time of movement |

## Contracts and catalogues

```mermaid
erDiagram
  PRICE_INDEX ||--o{ INDEX_VALUE : ""
  CONTRACT ||--o{ CONTRACT : ""
  PRICE_INDEX ||--o{ CONTRACT : ""
  CONTRACT ||--o{ CONTRACT_SCHEDULE : ""
  CONTRACT ||--o{ CATALOGUE : ""
  CATALOGUE ||--o{ CATALOGUE_ITEM : ""
  CATALOGUE_ITEM ||--o{ CATALOGUE_CHANGE : ""
  PRICE_INDEX {
    string index_code PK
  }
  INDEX_VALUE {
    string index_code PK, FK
    string period PK
    string recorded_by FK
  }
  CONTRACT {
    string contract_id PK
    string ent_code FK
    string supplier_id FK
    string owner_id FK
    string category_code FK
    string dptmt_code FK
    string index_code FK
    string amends_contract_id FK
    string terminated_by FK
  }
  CONTRACT_SCHEDULE {
    string contract_id PK, FK
    int seq PK
  }
  CATALOGUE {
    string catalogue_id PK
    string contract_id FK
  }
  CATALOGUE_ITEM {
    string item_id PK
    string catalogue_id FK
    string category_code FK
  }
  CATALOGUE_CHANGE {
    string change_id PK
    string item_id FK
    string decided_by FK
  }
```

### `price_index`

Published index that a rent or price clause may refer to.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `index_code` | VARCHAR | PK | Index, for example ILAT |
| `name` | VARCHAR |  | Full name |
| `publisher` | VARCHAR |  | Who publishes it |
| `source_url` | VARCHAR |  | Official page with the values |

### `index_value`

Published value per quarter, never changed afterwards.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `index_code` | VARCHAR | PK, FK to `price_index` | Index |
| `period` | VARCHAR | PK | Quarter, for example 2026-Q2 |
| `index_value` | DECIMAL(12,4) |  | Value |
| `published_on` | DATE |  | Date of publication |
| `recorded_by` | VARCHAR, optional | FK to `person` | Accountant, empty for the first load |

### `contract`

Framework contract, long-term contract or change to a long-term contract.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `contract_id` | VARCHAR | PK | Contract |
| `contract_type` | VARCHAR |  | Framework, long-term, or change to a long-term contract. Values: `FRAMEWORK`, `LONG_TERM`, `AMENDMENT` |
| `title` | VARCHAR |  | Title |
| `ent_code` | VARCHAR | FK to `ent` | Contracting entity |
| `supplier_id` | VARCHAR | FK to `supplier` | Supplier |
| `owner_id` | VARCHAR | FK to `person` | Business owner |
| `category_code` | VARCHAR, optional | FK to `category` | Category for scheduled instalments |
| `dptmt_code` | VARCHAR, optional | FK to `dptmt` | Department charged |
| `currency` | VARCHAR |  | Currency |
| `ceiling_amount` | DECIMAL(18,2) |  | Maximum contract value, the amount that is approved |
| `price_model` | VARCHAR |  | Fixed, by use, or tied to an index. Values: `FIXED`, `VARIABLE`, `INDEXED` |
| `base_amount` | DECIMAL(18,2), optional |  | Expected net amount per instalment, for an index at the base quarter |
| `range_pct` | DECIMAL(9,4), optional |  | By use: accepted difference from the expected amount in percent |
| `index_code` | VARCHAR, optional | FK to `price_index` | Index of the clause |
| `base_period` | VARCHAR, optional |  | Base quarter of the clause |
| `first_revision` | DATE, optional |  | First day with an adjusted amount, then once a year |
| `max_increase_pct` | DECIMAL(9,4), optional |  | Highest yearly increase covered by the approval |
| `amends_contract_id` | VARCHAR, optional | FK to `contract` | Change: the contract it belongs to |
| `start_date` | DATE |  | Start |
| `end_date` | DATE |  | End |
| `notice_days` | INTEGER |  | Notice period for termination |
| `payment_type` | VARCHAR |  | Payment type. Values: `STANDARD`, `RECURRING`, `DIRECT_DEBIT`, `CARD` |
| `mandate_ref` | VARCHAR, optional |  | Direct debit mandate |
| `ifrs16_scope` | BOOLEAN |  | Lease to be assessed under IFRS 16 by PSFT lease accounting |
| `terminated_to` | DATE, optional |  | Last day after an early termination |
| `terminated_by` | VARCHAR, optional | FK to `person` | Who terminated it |
| `status` | VARCHAR |  | State. A contract ends on its end date and never renews itself. Values: `DRAFT`, `ACTIVE`, `ENDED`, `TERMINATED` |

### `contract_schedule`

Expected instalments of a long-term contract.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `contract_id` | VARCHAR | PK, FK to `contract` | Contract |
| `seq` | INTEGER | PK | Instalment number |
| `due_date` | DATE |  | Expected invoice date |
| `service_from` | DATE |  | Service period start |
| `service_to` | DATE |  | Service period end |
| `net_amount` | DECIMAL(18,2) |  | Expected net amount, recalculated when an index value is recorded |
| `status` | VARCHAR |  | State. Values: `PLANNED`, `POSTED`, `CANCELLED` |
| `invoice_id` | VARCHAR, optional |  | Matched invoice |

### `catalogue`

Product catalogue made available by a framework contract.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `catalogue_id` | VARCHAR | PK | Catalogue |
| `contract_id` | VARCHAR | FK to `contract` | Framework contract |
| `name` | VARCHAR |  | Name |
| `source` | VARCHAR |  | Maintenance channel. Values: `MANUAL`, `API`, `PUNCHOUT` |
| `last_sync` | TIMESTAMP |  | Last update |

### `catalogue_item`

Orderable item.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `item_id` | VARCHAR | PK | Item |
| `catalogue_id` | VARCHAR | FK to `catalogue` | Catalogue |
| `sku` | VARCHAR |  | Supplier article number |
| `name` | VARCHAR |  | Name |
| `category_code` | VARCHAR | FK to `category` | Category |
| `unit` | VARCHAR |  | Unit |
| `price` | DECIMAL(18,2) |  | Contract price, net |
| `currency` | VARCHAR |  | Currency |
| `lead_days` | INTEGER |  | Delivery time |
| `active` | BOOLEAN |  | Visible to requesters |

### `catalogue_change`

Price or range change received from a supplier, released by a purchaser.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `change_id` | VARCHAR | PK | Change |
| `item_id` | VARCHAR | FK to `catalogue_item` | Item |
| `old_price` | DECIMAL(18,2) |  | Current price |
| `new_price` | DECIMAL(18,2) |  | Proposed price |
| `source` | VARCHAR |  | API or manual |
| `status` | VARCHAR |  | State. Values: `PROPOSED`, `ACCEPTED`, `REJECTED` |
| `decided_by` | VARCHAR, optional | FK to `person` | Purchaser |
| `created_at` | TIMESTAMP |  | Received |

## Requisition, approval and sourcing

```mermaid
erDiagram
  REQUISITION ||--o{ REQUISITION : ""
  TXN ||--o{ REQUISITION : ""
  REQUISITION ||--o{ REQUISITION_LINE : ""
  REQUISITION ||--o{ COST_SHARE : ""
  REQUISITION ||--o{ APPROVAL_STEP : ""
  REQUISITION ||--o{ RFQ : ""
  RFQ ||--o{ RFQ_BID : ""
  TXN {
    string txn_id PK
    string ent_code FK
  }
  REQUISITION {
    string pr_id PK
    string txn_id FK
    string ent_code FK
    string requester_id FK
    string site_id FK
    string dptmt_code FK
    string proj_code FK
    string supplier_id FK
    string contract_id FK
    string budget_id FK
    string replaces_pr_id FK
  }
  REQUISITION_LINE {
    string pr_id PK, FK
    int line_no PK
    string category_code FK
    string item_id FK
    string group_acct FK
  }
  COST_SHARE {
    string pr_id PK, FK
    int line_no PK
    int share_no PK
    string dptmt_code FK
    string proj_code FK
    string budget_id FK
  }
  APPROVAL_STEP {
    string step_id PK
    string pr_id FK
    string approver_id FK
    string acting_id FK
  }
  RFQ {
    string rfq_id PK
    string pr_id FK
    string buyer_id FK
    string awarded_supplier_id FK
  }
  RFQ_BID {
    string rfq_id PK, FK
    string supplier_id PK, FK
  }
```

### `txn`

One purchase from need to posting; groups all its documents.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `txn_id` | VARCHAR | PK | Transaction |
| `title` | VARCHAR |  | Title |
| `ent_code` | VARCHAR | FK to `ent` | Entity |
| `scenario` | VARCHAR, optional |  | Test scenario code, empty for real purchases |
| `created_at` | TIMESTAMP |  | Start |

### `requisition`

Purchase requisition.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `pr_id` | VARCHAR | PK | Requisition |
| `txn_id` | VARCHAR | FK to `txn` | Transaction |
| `ent_code` | VARCHAR | FK to `ent` | Buying entity |
| `requester_id` | VARCHAR | FK to `person` | Requester |
| `title` | VARCHAR |  | What is needed |
| `justification` | VARCHAR |  | Business reason |
| `channel` | VARCHAR |  | Buying channel. Values: `CATALOGUE`, `ONE_OFF`, `LONG_TERM` |
| `coding_basis` | VARCHAR |  | Drives the approval route. Values: `DPTMT`, `PROJ` |
| `site_id` | VARCHAR | FK to `site` | Delivery address; decides on the tax of goods |
| `dptmt_code` | VARCHAR | FK to `dptmt` | Department charged |
| `proj_code` | VARCHAR, optional | FK to `project` | Project charged |
| `supplier_id` | VARCHAR, optional | FK to `supplier` | Proposed supplier |
| `contract_id` | VARCHAR, optional | FK to `contract` | Framework or long-term contract |
| `currency` | VARCHAR |  | Currency |
| `total_net` | DECIMAL(18,2) |  | Net total |
| `total_eur` | DECIMAL(18,2) |  | Net total in EUR that decides on the approval levels. For long-term contracts the maximum value |
| `payment_type` | VARCHAR |  | Payment type. Values: `STANDARD`, `RECURRING`, `DIRECT_DEBIT`, `CARD` |
| `advance_pct` | DECIMAL(9,4) |  | Advance payment in percent |
| `budget_id` | VARCHAR, optional | FK to `budget` | Budget checked |
| `budget_result` | VARCHAR, optional |  | Result of the budget check, empty until then. Values: `OK`, `OVER`, `NO_BUDGET`, `BLOCKED` |
| `needed_by` | DATE, optional |  | Wanted delivery date, for contracts the first day of service. Its year decides on the budget. Empty: as soon as possible |
| `replaces_pr_id` | VARCHAR, optional | FK to `requisition` | Earlier version that was sent back, withdrawn or rejected |
| `status` | VARCHAR |  | State. Values: `SUBMITTED`, `PENDING_APPROVAL`, `SOURCING`, `AWARDED`, `APPROVED`, `ORDERING`, `ORDERED`, `REJECTED`, `SENT_BACK`, `WITHDRAWN`, `BUDGET_BLOCKED` |
| `created_at` | TIMESTAMP |  | Created |

### `requisition_line`

Requisition line with accounting coding.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `pr_id` | VARCHAR | PK, FK to `requisition` | Requisition |
| `line_no` | INTEGER | PK | Line |
| `description` | VARCHAR |  | Description |
| `category_code` | VARCHAR | FK to `category` | Category |
| `item_id` | VARCHAR, optional | FK to `catalogue_item` | Catalogue item |
| `qty` | DECIMAL(18,3) |  | Quantity |
| `unit` | VARCHAR |  | Unit |
| `unit_price` | DECIMAL(18,2) |  | Net unit price |
| `net_amount` | DECIMAL(18,2) |  | Net amount |
| `group_acct` | VARCHAR | FK to `group_acct` | Group account |
| `local_acct` | VARCHAR |  | Local account |

### `cost_share`

Split of a line over several departments or projects.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `pr_id` | VARCHAR | PK, FK to `requisition` | Requisition |
| `line_no` | INTEGER | PK | Line. A line without shares is charged to the requisition's own department and project |
| `share_no` | INTEGER | PK | Share |
| `dptmt_code` | VARCHAR | FK to `dptmt` | Department charged |
| `proj_code` | VARCHAR, optional | FK to `project` | Project charged |
| `pct` | DECIMAL(9,4) |  | Share in percent. The shares of a line add up to 100 |
| `budget_id` | VARCHAR, optional | FK to `budget` | Budget charged |

### `approval_step`

One decision required in an approval route.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `step_id` | VARCHAR | PK | Step |
| `pr_id` | VARCHAR | FK to `requisition` | Requisition |
| `round` | INTEGER |  | Increases when a changed amount needs new approval |
| `seq` | INTEGER |  | Order in the route |
| `approver_id` | VARCHAR | FK to `person` | Approver by rule |
| `acting_id` | VARCHAR | FK to `person` | Approver or active substitute |
| `basis` | VARCHAR |  | Why this person. Values: `DPTMT_HIERARCHY`, `PROJECT_OWNER`, `PROJECT_RUNTIME`, `PROJECT_LEVEL`, `COST_SHARE`, `BUDGET_OVERRIDE` |
| `level` | INTEGER, optional |  | Approval level this person covers, empty for chosen and budget approvers |
| `status` | VARCHAR |  | State. Values: `WAITING`, `PENDING`, `APPROVED`, `REJECTED`, `CANCELLED` |
| `decided_at` | TIMESTAMP, optional |  | Decision time |
| `comment` | VARCHAR, optional |  | Comment |

### `rfq`

Sourcing event.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `rfq_id` | VARCHAR | PK | Sourcing event |
| `pr_id` | VARCHAR | FK to `requisition` | Requisition |
| `buyer_id` | VARCHAR | FK to `person` | Purchaser |
| `due_date` | DATE |  | Deadline |
| `status` | VARCHAR |  | State. Values: `PREPARED`, `OPEN`, `BIDS_IN`, `AWARDED`, `CANCELLED` |
| `awarded_supplier_id` | VARCHAR, optional | FK to `supplier` | Winner |
| `award_reason` | VARCHAR, optional |  | Justification kept for audit |

### `rfq_bid`

Supplier invited to a sourcing event and its offer.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `rfq_id` | VARCHAR | PK, FK to `rfq` | Sourcing event |
| `supplier_id` | VARCHAR | PK, FK to `supplier` | Bidder |
| `net_amount` | DECIMAL(18,2), optional |  | Offer, empty until received |
| `delivery_days` | INTEGER, optional |  | Delivery time |
| `quality_score` | INTEGER, optional |  | 0 to 100, scored by the purchaser |

## Order and receipt

```mermaid
erDiagram
  PURCHASE_ORDER ||--o{ PO_LINE : ""
  PURCHASE_ORDER ||--o{ RECEIPT : ""
  RECEIPT ||--o{ RECEIPT_LINE : ""
  PURCHASE_ORDER {
    string po_id PK
    string txn_id FK
    string pr_id FK
    string ent_code FK
    string supplier_id FK
    string site_id FK
    string buyer_id FK
    string closed_by FK
  }
  PO_LINE {
    string po_id PK, FK
    int line_no PK
    string category_code FK
    string group_acct FK
  }
  RECEIPT {
    string receipt_id PK
    string po_id FK
    string received_by FK
    string on_behalf_of FK
  }
  RECEIPT_LINE {
    string receipt_id PK, FK
    int line_no PK
  }
```

### `purchase_order`

Purchase order.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `po_id` | VARCHAR | PK | Order |
| `txn_id` | VARCHAR | FK to `txn` | Transaction |
| `pr_id` | VARCHAR | FK to `requisition` | Requisition |
| `ent_code` | VARCHAR | FK to `ent` | Entity |
| `supplier_id` | VARCHAR | FK to `supplier` | Supplier |
| `site_id` | VARCHAR | FK to `site` | Delivery address sent to the supplier |
| `buyer_id` | VARCHAR, optional | FK to `person` | Purchaser, empty when created automatically |
| `currency` | VARCHAR |  | Currency |
| `total_net` | DECIMAL(18,2) |  | Net total |
| `payment_type` | VARCHAR |  | Payment type. Values: `STANDARD`, `RECURRING`, `DIRECT_DEBIT`, `CARD` |
| `payment_terms_days` | INTEGER |  | Payment term |
| `advance_pct` | DECIMAL(9,4) |  | Agreed advance |
| `status` | VARCHAR |  | State. CLOSED: ended before everything was delivered. Values: `SENT`, `PARTLY_RECEIVED`, `RECEIVED`, `CLOSED` |
| `sent_at` | TIMESTAMP |  | Sent to supplier |
| `closed_by` | VARCHAR, optional | FK to `person` | Who closed it early |
| `closed_at` | TIMESTAMP, optional |  | Closed early |

### `po_line`

Order line with quantities used for matching.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `po_id` | VARCHAR | PK, FK to `purchase_order` | Order |
| `line_no` | INTEGER | PK | Line |
| `description` | VARCHAR |  | Description |
| `category_code` | VARCHAR | FK to `category` | Category |
| `qty` | DECIMAL(18,3) |  | Ordered |
| `unit` | VARCHAR |  | Unit |
| `unit_price` | DECIMAL(18,2) |  | Net unit price |
| `net_amount` | DECIMAL(18,2) |  | Net amount |
| `group_acct` | VARCHAR | FK to `group_acct` | Group account |
| `local_acct` | VARCHAR |  | Local account |
| `qty_received` | DECIMAL(18,3) |  | Received so far |
| `qty_invoiced` | DECIMAL(18,3) |  | Invoiced so far |

### `receipt`

Goods receipt or service confirmation.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `receipt_id` | VARCHAR | PK | Receipt |
| `po_id` | VARCHAR | FK to `purchase_order` | Order |
| `received_by` | VARCHAR | FK to `person` | Person confirming |
| `on_behalf_of` | VARCHAR, optional | FK to `person` | Absent requester when a substitute confirms |
| `received_at` | TIMESTAMP |  | Date of delivery or service |
| `note` | VARCHAR, optional |  | Remark |

### `receipt_line`

Quantity received, negative for returns.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `receipt_id` | VARCHAR | PK, FK to `receipt` | Receipt |
| `line_no` | INTEGER | PK | Order line |
| `qty` | DECIMAL(18,3) |  | Quantity |

## Invoice and posting

```mermaid
erDiagram
  direction LR
  INVOICE ||--o{ INVOICE : ""
  INVOICE ||--o{ INVOICE_READING : ""
  INVOICE ||--o{ INVOICE_LINE : ""
  INVOICE ||--o{ INVOICE_TAX : ""
  INVOICE ||--o{ INVOICE_EXCEPTION : ""
  INVOICE ||--o{ ADVANCE_SETTLEMENT : ""
  INVOICE ||--o{ POSTING_LINE : ""
  INVOICE ||--o{ ASSET_CANDIDATE : ""
  INVOICE ||--o{ DEFERRAL : ""
  INVOICE ||--o{ PSFT_VOUCHER : ""
  OUTBOUND_MESSAGE ||--o{ PSFT_VOUCHER : ""
  INVOICE {
    string invoice_id PK
    string txn_id FK
    string ent_code FK
    string supplier_id FK
    string po_id FK
    string contract_id FK
    string corrects_invoice_id FK
    string service_by FK
  }
  INVOICE_READING {
    string reading_id PK
    string txn_id FK
    string ent_code FK
    string invoice_id FK
    string checked_by FK
  }
  INVOICE_LINE {
    string invoice_id PK, FK
    int line_no PK
    string category_code FK
    string group_acct FK
  }
  INVOICE_TAX {
    string invoice_id PK, FK
    int line_no PK
    string component PK
  }
  INVOICE_EXCEPTION {
    string exception_id PK
    string invoice_id FK
    string resolved_by FK
  }
  ADVANCE_SETTLEMENT {
    string advance_invoice_id PK, FK
    string final_invoice_id PK, FK
  }
  POSTING_LINE {
    string invoice_id PK, FK
    int seq PK
    string group_acct FK
  }
  ASSET_CANDIDATE {
    string asset_id PK
    string invoice_id FK
    string ent_code FK
  }
  DEFERRAL {
    string invoice_id PK, FK
    string period PK
    string group_acct FK
  }
  OUTBOUND_MESSAGE {
    string message_id PK
    string txn_id FK
  }
  PSFT_VOUCHER {
    string invoice_id PK, FK
    string message_id FK
  }
```

### `invoice`

Supplier invoice, advance invoice, credit note or card charge.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `invoice_id` | VARCHAR | PK | Internal number |
| `txn_id` | VARCHAR | FK to `txn` | Transaction |
| `doc_type` | VARCHAR |  | Document type. Values: `INVOICE`, `ADVANCE`, `CREDIT_NOTE`, `CARD_CHARGE` |
| `supplier_invoice_no` | VARCHAR |  | Supplier's number |
| `ent_code` | VARCHAR | FK to `ent` | Entity |
| `supplier_id` | VARCHAR | FK to `supplier` | Supplier |
| `po_id` | VARCHAR, optional | FK to `purchase_order` | Order |
| `contract_id` | VARCHAR, optional | FK to `contract` | Long-term contract |
| `contract_seq` | INTEGER, optional |  | Instalment |
| `corrects_invoice_id` | VARCHAR, optional | FK to `invoice` | Invoice corrected by a credit note |
| `issue_date` | DATE |  | Invoice date |
| `tax_point` | DATE |  | Day whose tax rates apply: as stated (BT-7), else delivery (BT-72), else end of the invoiced period, else invoice date |
| `due_date` | DATE |  | Calculated due date |
| `currency` | VARCHAR |  | Currency |
| `net_amount` | DECIMAL(18,2) |  | Net, negative for credit notes |
| `tax_charged` | DECIMAL(18,2) |  | Tax shown by the supplier |
| `gross_amount` | DECIMAL(18,2) |  | Gross |
| `advance_deducted` | DECIMAL(18,2) |  | Net advance deducted on a final invoice |
| `payable_amount` | DECIMAL(18,2) |  | Open amount passed to PSFT |
| `iban` | VARCHAR, optional |  | Bank account printed on the invoice |
| `payment_type` | VARCHAR |  | Payment type. Values: `STANDARD`, `RECURRING`, `DIRECT_DEBIT`, `CARD` |
| `intake_channel` | VARCHAR |  | How it arrived. Values: `APPROVED_PLATFORM`, `PEPPOL`, `EMAIL`, `CARD_FEED` |
| `status` | VARCHAR |  | State. Values: `TO_CONFIRM`, `RECEIVED`, `EXCEPTION`, `READY`, `RELEASED`, `POSTED`, `REFUSED` |
| `service_by` | VARCHAR, optional | FK to `person` | Contract by use: who checked the service and the quantity |
| `service_ok` | BOOLEAN, optional |  | Contract by use: confirmed or not |
| `service_note` | VARCHAR, optional |  | Contract by use: meter reading or what is wrong |
| `posted_by` | VARCHAR, optional |  | Accountant or SYSTEM for automatic posting |
| `received_at` | TIMESTAMP |  | Arrival |
| `source_format` | VARCHAR |  | XML language, a PDF with embedded XML, or PAGE for a PDF, scan or photo without data. Values: `UBL`, `CII`, `HYBRID_PDF`, `PAGE` |
| `source_profile` | VARCHAR |  | Rule set named by the supplier, such as XRechnung 3.0. For PAGE: how the page was read |
| `source_file` | BYTEA |  | Original file, byte for byte. Target: key of the file in the object storage |
| `source_sha256` | VARCHAR |  | Fingerprint of the original |

### `invoice_reading`

PDF, scan or photo of an invoice with the values proposed by the system and confirmed by an accountant.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `reading_id` | VARCHAR | PK | Internal number of the page or file |
| `txn_id` | VARCHAR, optional | FK to `txn` | Transaction, once an order or contract is known |
| `ent_code` | VARCHAR, optional | FK to `ent` | Entity of the transaction. Empty: all accountants see the page |
| `source_file` | BYTEA |  | Original file, byte for byte. Target: key of the file in the object storage |
| `source_sha256` | VARCHAR |  | Fingerprint of the original. The same file is accepted only once unless it was returned |
| `channel` | VARCHAR |  | How it arrived. Values: `APPROVED_PLATFORM`, `PEPPOL`, `EMAIL`, `CARD_FEED` |
| `method` | VARCHAR |  | Text in the PDF, text recognition, or nothing readable. Values: `TEXT`, `OCR`, `NONE` |
| `proposal` | VARCHAR |  | JSON: value, confidence and place on the page for each field |
| `confirmed` | VARCHAR, optional |  | JSON: values confirmed by the accountant. They count as the content of the invoice |
| `second_person` | BOOLEAN |  | True when the accountant typed the supplier, the bank account, the currency, an amount, the document type, the order or the contract number. Another accountant then releases the invoice |
| `status` | VARCHAR |  | Progress. Values: `RECEIVED`, `OPEN`, `CONFIRMED`, `RETURNED` |
| `invoice_id` | VARCHAR, optional | FK to `invoice` | Resulting invoice |
| `received_at` | TIMESTAMP |  | Arrival |
| `checked_by` | VARCHAR, optional | FK to `person` | Accountant who compared the page |
| `checked_at` | TIMESTAMP, optional |  | Time of the comparison |

### `invoice_line`

Invoice line, coded and matched on its own.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `invoice_id` | VARCHAR | PK, FK to `invoice` | Invoice |
| `line_no` | INTEGER | PK | Line |
| `po_line_no` | INTEGER, optional |  | Order line |
| `description` | VARCHAR |  | Description |
| `category_code` | VARCHAR | FK to `category` | Category |
| `qty` | DECIMAL(18,3) |  | Quantity |
| `unit_price` | DECIMAL(18,2) |  | Net unit price |
| `net_amount` | DECIMAL(18,2) |  | Net amount |
| `tax_charged_rate` | DECIMAL(9,5) |  | Rate shown by the supplier. Several taxes on one line are added up, for example GST and QST. The split per tax is in invoice_tax |
| `group_acct` | VARCHAR | FK to `group_acct` | Group account |
| `local_acct` | VARCHAR |  | Local account |

### `invoice_tax`

Tax determined per line and component.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `invoice_id` | VARCHAR | PK, FK to `invoice` | Invoice |
| `line_no` | INTEGER | PK | Line |
| `component` | VARCHAR | PK | VAT, GST, QST, HST or SALES. Values: `VAT`, `GST`, `QST`, `HST`, `SALES` |
| `tax_code` | VARCHAR |  | Tax code |
| `treatment` | VARCHAR |  | Mechanism, including USE_TAX |
| `rate` | DECIMAL(9,5) |  | Rate |
| `base_amount` | DECIMAL(18,2) |  | Base |
| `tax_amount` | DECIMAL(18,2) |  | Tax by rule |
| `charged_amount` | DECIMAL(18,2) |  | Share of the tax shown on the invoice |
| `recoverable_pct` | DECIMAL(9,5) |  | Share recoverable by rule |
| `recoverable_amount` | DECIMAL(18,2) |  | Deducted. Never more than the tax shown, unless self-assessed |
| `legal_ref` | VARCHAR |  | Legal basis |

### `invoice_exception`

Reason why an invoice cannot be posted yet.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `exception_id` | VARCHAR | PK | Exception |
| `invoice_id` | VARCHAR | FK to `invoice` | Invoice |
| `kind` | VARCHAR |  | Type. Values: `PRICE`, `QUANTITY`, `DUPLICATE`, `BANK_MISMATCH`, `TAX_MISMATCH`, `TAX_REVIEW`, `AMOUNT`, `CEILING`, `SETTLEMENT`, `NO_APPROVAL`, `SERVICE` |
| `detail` | VARCHAR |  | Explanation |
| `owner_role` | VARCHAR |  | Role that must act. Values: `PURCHASER`, `ACCOUNTANT` |
| `status` | VARCHAR |  | State. Values: `OPEN`, `ACCEPTED`, `REFUSED` |
| `resolved_by` | VARCHAR, optional | FK to `person` | Person |
| `resolution` | VARCHAR, optional |  | Reason given |

### `advance_settlement`

Advance consumed by a final invoice.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `advance_invoice_id` | VARCHAR | PK, FK to `invoice` | Advance invoice |
| `final_invoice_id` | VARCHAR | PK, FK to `invoice` | Final invoice |
| `net_amount` | DECIMAL(18,2) |  | Net amount deducted |

### `posting_line`

Proposed journal line sent to PSFT, in local and group accounts.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `invoice_id` | VARCHAR | PK, FK to `invoice` | Invoice |
| `seq` | INTEGER | PK | Line |
| `side` | VARCHAR |  | Debit or credit. Values: `D`, `C` |
| `local_acct` | VARCHAR |  | Local account |
| `group_acct` | VARCHAR | FK to `group_acct` | Group account |
| `dptmt_code` | VARCHAR, optional |  | Department |
| `proj_code` | VARCHAR, optional |  | Project |
| `amount` | DECIMAL(18,2) |  | Amount in document currency |
| `text` | VARCHAR |  | Posting text |

### `asset_candidate`

Capitalised line handed to the PSFT asset register.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `asset_id` | VARCHAR | PK | Candidate |
| `invoice_id` | VARCHAR | FK to `invoice` | Invoice |
| `line_no` | INTEGER |  | Line |
| `ent_code` | VARCHAR | FK to `ent` | Entity |
| `asset_class` | VARCHAR |  | Asset profile |
| `description` | VARCHAR |  | Description |
| `cost` | DECIMAL(18,2) |  | Acquisition cost |
| `currency` | VARCHAR |  | Currency |
| `in_service_date` | DATE |  | Start of depreciation |
| `useful_life_months` | INTEGER |  | Depreciation period |

### `deferral`

Monthly release of a prepaid expense.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `invoice_id` | VARCHAR | PK, FK to `invoice` | Invoice |
| `period` | VARCHAR | PK | Month, YYYY-MM |
| `amount` | DECIMAL(18,2) |  | Amount released |
| `group_acct` | VARCHAR | FK to `group_acct` | Expense account |

### `outbound_message`

Transactional outbox to other systems.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `message_id` | VARCHAR | PK | Message and idempotency key |
| `txn_id` | VARCHAR | FK to `txn` | Transaction |
| `target` | VARCHAR |  | Receiving system. Values: `PSFT`, `KYRIBA`, `SUPPLIER`, `APPROVED_PLATFORM` |
| `message_type` | VARCHAR |  | Message type |
| `ref_id` | VARCHAR |  | Source document |
| `payload` | VARCHAR |  | JSON payload |
| `status` | VARCHAR |  | SENT is final where the receiver does not answer. Values: `QUEUED`, `SENT`, `CONFIRMED`, `FAILED` |
| `attempts` | INTEGER |  | How often it was sent |
| `error` | VARCHAR, optional |  | Last refusal by the receiver, in its words |
| `created_at` | TIMESTAMP |  | Created |
| `sent_at` | TIMESTAMP, optional |  | Last sent |
| `answered_at` | TIMESTAMP, optional |  | Last answer |

### `psft_voucher`

What PSFT reported back about a posted invoice.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `invoice_id` | VARCHAR | PK, FK to `invoice` | Invoice |
| `message_id` | VARCHAR | FK to `outbound_message` | Message that PSFT accepted |
| `business_unit` | VARCHAR |  | PSFT business unit |
| `voucher_id` | VARCHAR |  | Voucher number in PSFT |
| `confirmed_at` | TIMESTAMP |  | Received |
| `payment_status` | VARCHAR |  | As reported by PSFT; NONE for a card purchase, which the card statement settles. Values: `NONE`, `OPEN`, `PAID` |
| `paid_on` | DATE, optional |  | Payment date reported by PSFT |

## Audit, control and AI

```mermaid
erDiagram
  direction LR
  LEDGER_ANCHOR ||--o{ LEDGER_TIMESTAMP : ""
  EVENT_LOG {
    int seq PK
  }
  EVENT_TEXT {
    int seq PK
    string field PK
  }
  LEDGER_ANCHOR {
    timestamp anchor_hour PK
  }
  LEDGER_TIMESTAMP {
    timestamp anchor_hour PK, FK
  }
  REMINDER {
    string reminder_id PK
    string txn_id FK
    string contract_id FK
    string person_id FK
  }
  CONTROL_ALERT {
    string alert_id PK
    string reviewed_by FK
  }
  AI_SUGGESTION {
    string suggestion_id PK
    string person_id FK
  }
  REQUEST_KEY {
    string request_key PK
    string person_id FK
  }
```

### `event_log`

Append-only, hash-chained record of every action.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `seq` | BIGINT | PK | Position in the chain |
| `occurred_at` | TIMESTAMP |  | Time |
| `actor_id` | VARCHAR |  | Pseudonym of the person (person.log_id), SYSTEM or the supplier ID |
| `actor_role` | VARCHAR |  | Role used |
| `action` | VARCHAR |  | What happened |
| `txn_id` | VARCHAR, optional |  | Transaction |
| `doc_id` | VARCHAR, optional |  | Document |
| `process_id` | VARCHAR, optional |  | BPMN process |
| `node_id` | VARCHAR, optional |  | BPMN step |
| `detail` | VARCHAR |  | JSON details with pseudonyms. For a typed text only its salted fingerprint |
| `prev_hash` | VARCHAR |  | Hash of the previous entry |
| `hash` | VARCHAR |  | SHA-256 over this entry and prev_hash |

### `event_text`

Texts typed by people, kept beside the log so that they can be deleted without breaking the chain.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `seq` | BIGINT | PK | Log entry |
| `field` | VARCHAR | PK | Name of the detail, for example comment or reason |
| `salt` | VARCHAR |  | Random value. Without it nobody can guess a deleted text from its fingerprint |
| `text` | VARCHAR |  | What the person wrote |

### `ledger_anchor`

Hourly seal: proof that the event log existed in this form.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `anchor_hour` | TIMESTAMP | PK | Start of the sealed hour, UTC. Entries of earlier hours that were not yet sealed are included |
| `first_seq` | BIGINT |  | First entry covered, the one after the previous seal |
| `last_seq` | BIGINT |  | Last entry covered |
| `root_hash` | VARCHAR |  | Merkle root of the covered entries |
| `sealed_at` | TIMESTAMP |  | Time of sealing |

### `ledger_timestamp`

Outside proof of the time of a seal. A row of its own, because the token arrives after the seal and seals never change. Empty in the prototype.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `anchor_hour` | TIMESTAMP | PK, FK to `ledger_anchor` | Seal |
| `provider` | VARCHAR |  | Qualified trust service provider |
| `token` | BYTEA |  | RFC 3161 token over the Merkle root |
| `received_at` | TIMESTAMP |  | Arrival of the token |

### `reminder`

Reminders for open steps and notice dates.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `reminder_id` | VARCHAR | PK | Reminder |
| `txn_id` | VARCHAR, optional | FK to `txn` | Transaction with the open step |
| `contract_id` | VARCHAR, optional | FK to `contract` | Contract, for NOTICE only |
| `person_id` | VARCHAR | FK to `person` | Who is reminded or informed |
| `kind` | VARCHAR |  | To the person who must act, to the manager, or before the notice date of a contract. Values: `REMINDER`, `ESCALATION`, `NOTICE` |
| `process_id` | VARCHAR |  | BPMN process |
| `node_id` | VARCHAR |  | BPMN step that waits |
| `waiting_since` | TIMESTAMP |  | Since when the step is open, for NOTICE the last day for the notice |
| `created_at` | TIMESTAMP |  | Created |

### `control_alert`

Finding of an automatic control, reviewed by supervision.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `alert_id` | VARCHAR | PK | Alert |
| `rule` | VARCHAR |  | Control |
| `severity` | VARCHAR |  | Severity. Values: `LOW`, `MEDIUM`, `HIGH` |
| `txn_id` | VARCHAR, optional |  | Transaction |
| `detail` | VARCHAR |  | Finding |
| `status` | VARCHAR |  | State. Values: `OPEN`, `REVIEWED` |
| `reviewed_by` | VARCHAR, optional | FK to `person` | Reviewer |
| `conclusion` | VARCHAR, optional |  | Review result |
| `created_at` | TIMESTAMP |  | Raised |

### `ai_suggestion`

Every AI proposal with the human decision on it.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `suggestion_id` | VARCHAR | PK | Suggestion |
| `kind` | VARCHAR |  | Use case |
| `model` | VARCHAR |  | Model and version |
| `input_text` | VARCHAR |  | Input |
| `output_json` | VARCHAR |  | Proposal with reasons |
| `confidence` | DECIMAL(5,4) |  | 0 to 1 |
| `person_id` | VARCHAR, optional | FK to `person` | User |
| `outcome` | VARCHAR |  | What the person did with it. PROPOSED: not used so far. Values: `PROPOSED`, `ACCEPTED`, `CHANGED` |
| `created_at` | TIMESTAMP |  | Created |

### `request_key`

Requests already carried out, so that a second click or a repetition after a lost connection changes nothing. Kept for one day.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `request_key` | VARCHAR | PK | Random key the browser gives to each request |
| `person_id` | VARCHAR | FK to `person` | Who sent it |
| `path` | VARCHAR |  | Address of the request |
| `answer` | VARCHAR, optional |  | First answer in JSON, empty when it had no content of its own |
| `created_at` | TIMESTAMP |  | Received, real time |

## Link to the process engine

```mermaid
erDiagram
  PROCESS_COMMAND {
    int seq PK
  }
  PROCESS_STEP {
    string job_id PK
  }
```

### `process_command`

Order to the process engine, written in the same transaction as the business change.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `seq` | BIGINT | PK | Order of sending |
| `business_key` | VARCHAR |  | Purchase, finding or run; sent one after the other per key |
| `action` | VARCHAR |  | Start a process, finish a person's step, report an outside event, hand a step to another person, end a process early. Values: `START`, `COMPLETE`, `SIGNAL`, `ASSIGN`, `CANCEL` |
| `process_id` | VARCHAR |  | BPMN process |
| `node_id` | VARCHAR, optional |  | BPMN step, empty for a start |
| `assignee_id` | VARCHAR, optional |  | Approver whose step is finished |
| `variables` | VARCHAR |  | JSON values for the process |
| `target_id` | VARCHAR, optional |  | Task or waiting place found in the engine, stored before sending |
| `status` | VARCHAR |  | State. Values: `QUEUED`, `DONE`, `FAILED` |
| `created_at` | TIMESTAMP |  | Created |

### `process_step`

Automatic step already carried out, so that a repeated job has no second effect.

| Column | Type | Key | Meaning |
| --- | --- | --- | --- |
| `job_id` | VARCHAR | PK | Job of the process engine |
| `process_id` | VARCHAR |  | BPMN process |
| `node_id` | VARCHAR |  | BPMN step |
| `result` | VARCHAR |  | JSON values returned to the process |
| `created_at` | TIMESTAMP |  | Done |

## Row rules

In PostgreSQL every person sees and changes only the rows of this list. It is generated from [`db/postgres_hardening.sql`](../db/postgres_hardening.sql). The rules come on top of the checks in the application: a person who may write a row still has to pass the segregation of duties and the locks on finished documents. The background worker of the system sees all rows, internal audit has an own role that reads all rows and writes none.

| Table | Who sees a row | Who adds one | Who changes one |
| --- | --- | --- | --- |
| `txn` | Purchasers, accountants and supervision of the entity; requester, approvers, the substitute for the receipt and the manager of a person with a late step | Purchasers and accountants of the entity; requesters of the entity | Purchasers and accountants of the entity |
| `requisition` | Purchasers, accountants and supervision of the entity; the requester; its approvers; the substitute for the receipt; the manager of a person with a late step | The requester, in an entity where he or she may buy | Purchasers and accountants of the entity; the requester; its approvers |
| `requisition_line` | Whoever sees the requisition | Purchasers and accountants of the entity; the requester | Purchasers and accountants of the entity; the requester |
| `cost_share` | Whoever sees the requisition | Purchasers and accountants of the entity; the requester | Purchasers and accountants of the entity; the requester |
| `approval_step` | Whoever sees the requisition | Purchasers and accountants of the entity; the requester; its approvers | Purchasers and accountants of the entity; its approvers |
| `rfq` | Whoever sees the requisition | Purchasers and accountants of the entity | Purchasers and accountants of the entity |
| `rfq_bid` | Purchasers, accountants and supervision of the entity | Purchasers and accountants of the entity | Purchasers and accountants of the entity |
| `purchase_order` | Purchasers, accountants and supervision of the entity; the requester; the substitute for the receipt | Purchasers and accountants of the entity | Purchasers and accountants of the entity; the requester; the substitute for the receipt |
| `po_line` | Whoever sees the order | Purchasers and accountants of the entity | Purchasers and accountants of the entity; the requester; the substitute for the receipt |
| `receipt` | Whoever sees the order | The person who confirms, in the own name | Nobody |
| `receipt_line` | Whoever sees the receipt | The person who confirms | Nobody |
| `contract` | Everybody, for framework contracts; purchasers, accountants and supervision of the entity; the contract owner; requester and approvers of the contract | Purchasers and accountants of the entity | Purchasers and accountants of the entity |
| `contract_schedule` | Whoever sees the contract | Purchasers and accountants of the entity | Purchasers and accountants of the entity |
| `index_value` | Everybody | Accountants, in their own name | Nobody |
| `invoice` | Purchasers, accountants and supervision of the entity; requester and the substitute for the receipt | Purchasers and accountants of the entity | Purchasers and accountants of the entity |
| `invoice_reading` | Accountants and supervision of the entity; all accountants and supervision while the entity is unknown | Accountants of the entity; all accountants while the entity is unknown | Accountants of the entity; all accountants while the entity is unknown |
| `invoice_line` | Whoever sees the invoice | Purchasers and accountants of the entity | Purchasers and accountants of the entity |
| `invoice_tax` | Whoever sees the invoice | Purchasers and accountants of the entity | Nobody |
| `invoice_exception` | Whoever sees the invoice | Purchasers and accountants of the entity | Purchasers and accountants of the entity |
| `posting_line` | Whoever sees the invoice | Purchasers and accountants of the entity | Nobody |
| `asset_candidate` | Whoever sees the invoice | Purchasers and accountants of the entity | Purchasers and accountants of the entity |
| `deferral` | Whoever sees the invoice | Purchasers and accountants of the entity | Nobody |
| `psft_voucher` | Whoever sees the invoice | Nobody | Nobody |
| `advance_settlement` | Whoever sees the final invoice | Purchasers and accountants of the entity | Nobody |
| `budget` | Purchasers, accountants and supervision of the entity; the manager of the department or the owner of the project | Nobody | Nobody |
| `commitment` | Whoever sees the budget | Purchasers and accountants of the entity | Nobody |
| `outbound_message` | Purchasers, accountants and supervision of the entity | Purchasers and accountants of the entity | Purchasers and accountants of the entity |
| `event_log` | The person who acted; requester and the substitute for the receipt; supervision, for entries without a transaction; purchasers, accountants and supervision of the entity | Nobody | Nobody |
| `event_text` | Whoever sees the log entry | The person who acted | Nobody |
| `ledger_anchor` | Supervision | Nobody | Nobody |
| `ledger_timestamp` | Supervision | Nobody | Nobody |
| `reminder` | The person; supervision | Nobody | Nobody |
| `control_alert` | Supervision | Every known person, only as an open finding | Supervision |
| `ai_suggestion` | The person; supervision | The person | The person |
| `delegation` | Everybody | The absent person or the direct manager, in the own name | The absent person; the substitute; the manager of the absent person |
| `catalogue` | Everybody | Purchasers | Purchasers |
| `catalogue_item` | Everybody | Purchasers | Purchasers |
| `catalogue_change` | Everybody | Purchasers | Purchasers |
| `process_command` | Nobody | Every known person | Nobody |
| `process_step` | Nobody | Nobody | Nobody |
| `request_key` | The person | The person | The person |

- `event_log`: entries are written only through a database function, which takes the person from the sign-in.
- `outbound_message`: a person can only put a refused message back into the queue. `request_key`: only the stored answer can be changed.
- `invoice`: the original file is hidden. Accountants of the entity and supervision get it through a function.
- Tables that are not listed hold master data and settings. Every person reads them, only the background worker writes them.

## Proposed changes

These changes are not built. They need data or a decision from COMP. The names are proposals.

| Subject | Today | Proposal | Needed first |
| --- | --- | --- | --- |
| Bank accounts of a supplier | One account in `supplier.iban`. Accounts in the USA and Canada are no IBANs | New table `supplier_bank_account`: supplier, kind (IBAN, US routing and account number, Canadian institution, transit and account number), number, currency, valid from and to. An invoice may show any account valid on that day. Everything else stops it, as today | Export of the supplier master from PSFT with all accounts |
| Supplier per entity | A supplier is open to all entities | New table `supplier_ent`: supplier, entity, payment term, order channel, active. It follows the business units in PSFT | Set-up of supplier sharing in PSFT |
| Finding the supplier of an invoice | By tax number only. A supplier without one cannot be found | New table `supplier_identifier`: supplier, scheme (tax number, SIREN, SIRET, GLN, Peppol address), value, unique per scheme. Search in this order. No match or several: an accountant chooses, a second one releases | Same export |
| Attachments | Only invoices keep their file | New table `attachment`: document, kind (offer, contract, delivery note, other), file key, fingerprint, person, time. Same reading rights as the document. Files never change; a new version is a new row | Decision on file types and maximum size |
| Original invoice files | In the database, `source_file` | In the object storage with a write lock. The table keeps key and fingerprint. The daily control compares a sample of files with their fingerprints | Target platform |
| Contact data of a person | Name and job title only | `email` and `language` from HRTB, for reminders and for the first language of the screens | Field list of HRTB |
| Departments above departments | No link. Approvals follow the persons, not the departments | `parent_code` on `dptmt`, for reports only | Structure in HRTB |
| Department on a project purchase | Mandatory, although the project carries the cost | Keep. The department of the requester explains who asked. It is information, not a second cost assignment | Confirmation by group accounting |

The delivery address, the tax point and the end of validity of a rule were proposals of the second review and are built.

Naming: the table `delegation` holds what the screens and the other documents call a **substitute**.
