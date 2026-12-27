-- P2P core data model for COMP.
-- Portable SQL: runs unchanged on PostgreSQL (target) and, with foreign keys and
-- CHECK clauses stripped, on DuckDB (prototype). The text after "--" on each line is
-- the column description used to generate docs/03-data-model.md.

-- @domain Organisation and reference data
-- @table ent | Legal entity (ENT) running its own books in PSFT
CREATE TABLE ent (
  ent_code VARCHAR PRIMARY KEY, -- Entity code
  name VARCHAR NOT NULL, -- Legal name
  is_mother BOOLEAN NOT NULL, -- True for MOTHER
  country VARCHAR NOT NULL, -- ISO 3166 country
  state_province VARCHAR, -- State or province, needed for US and Canadian tax
  tax_regime VARCHAR NOT NULL CHECK (tax_regime IN ('EU_VAT','CA_GST','US_SALES','OTHER_VAT')), -- Tax family
  currency VARCHAR NOT NULL, -- Functional currency
  proj_code_mandatory BOOLEAN NOT NULL, -- PROJ_CODE required on every requisition of this ENT
  psft_business_unit VARCHAR NOT NULL, -- PSFT business unit
  tax_id VARCHAR UNIQUE -- VAT ID, GST number or EIN printed as buyer on invoices
);
-- @table group_acct | GROUP_ACCTS, the group IFRS chart of accounts
CREATE TABLE group_acct (
  group_acct VARCHAR PRIMARY KEY, -- Group account number
  name VARCHAR NOT NULL, -- Account name
  acct_type VARCHAR NOT NULL CHECK (acct_type IN ('EXPENSE','ASSET','PAYABLE','TAX','PREPAID','CLEARING')) -- Use in P2P postings
);
-- @table local_acct | LOCAL_ACCTS, local GAAP accounts; one group account has 1..n local accounts per ENT
CREATE TABLE local_acct (
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Entity
  local_acct VARCHAR NOT NULL, -- Local account number
  name VARCHAR NOT NULL, -- Local account name
  group_acct VARCHAR NOT NULL REFERENCES group_acct(group_acct), -- Parent group account
  is_default BOOLEAN NOT NULL, -- Proposed when the group account is chosen
  PRIMARY KEY (ent_code, local_acct)
);
-- @table site | Delivery addresses of the entities, replicated from the PSFT location table
CREATE TABLE site (
  site_id VARCHAR PRIMARY KEY, -- Delivery address
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Entity
  name VARCHAR NOT NULL, -- Short name
  address VARCHAR NOT NULL, -- Postal address printed on the order
  country VARCHAR NOT NULL, -- ISO 3166 country
  region VARCHAR, -- State or province, needed for US and Canadian tax
  is_default BOOLEAN NOT NULL, -- Proposed for new requisitions
  active BOOLEAN NOT NULL -- Usable for new requisitions
);
-- @table person | Employee, replicated from HRTB
CREATE TABLE person (
  person_id VARCHAR PRIMARY KEY, -- HRTB employee ID
  name VARCHAR NOT NULL, -- Display name
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Employing entity
  dptmt_code VARCHAR NOT NULL, -- Home department
  manager_id VARCHAR REFERENCES person(person_id), -- Direct manager
  job_title VARCHAR NOT NULL, -- Job title
  active BOOLEAN NOT NULL, -- False after leaving
  log_id VARCHAR NOT NULL UNIQUE -- Pseudonym from HRTB for the event log. It never changes and is never given to another person
);
-- @table role_assignment | P2P roles held by a person, per entity
CREATE TABLE role_assignment (
  person_id VARCHAR NOT NULL REFERENCES person(person_id), -- Person
  role VARCHAR NOT NULL CHECK (role IN ('REQUESTER','PURCHASER','APPROVER','ACCOUNTANT','SUPERVISOR','CONTROLLER','SECOND_APPROVER')), -- Role. One CONTROLLER per entity decides on purchases above budget, one SECOND_APPROVER on those of the top manager
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Entity in which the role may be used
  PRIMARY KEY (person_id, role, ent_code)
);
-- @table dptmt | Department (DPTMT_CODE), replicated from HRTB
CREATE TABLE dptmt (
  dptmt_code VARCHAR PRIMARY KEY, -- Department code
  name VARCHAR NOT NULL, -- Name
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Entity
  manager_id VARCHAR NOT NULL REFERENCES person(person_id) -- Responsible manager
);
-- @table project | Project (PROJ_CODE), may span several ENTs
CREATE TABLE project (
  proj_code VARCHAR PRIMARY KEY, -- Project code
  name VARCHAR NOT NULL, -- Name
  owner_id VARCHAR NOT NULL REFERENCES person(person_id), -- Accountable owner, always in the approval route
  active BOOLEAN NOT NULL -- Open for new requisitions
);
-- @table project_approver | People who may be chosen as approvers for a project at run time
CREATE TABLE project_approver (
  proj_code VARCHAR NOT NULL REFERENCES project(proj_code), -- Project
  person_id VARCHAR NOT NULL REFERENCES person(person_id), -- Candidate approver, any ENT
  responsibility VARCHAR NOT NULL, -- Area covered, for example technical or finance
  PRIMARY KEY (proj_code, person_id)
);
-- @table approval_level | Amounts from which further managers up the reporting line must approve
CREATE TABLE approval_level (
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Entity that buys
  level INTEGER NOT NULL CHECK (level >= 1), -- 1 is the direct manager, 2 the next manager up, and so on
  above_eur DECIMAL(18,2) NOT NULL, -- Needed when the net total in EUR is higher than this
  valid_from DATE NOT NULL, -- Start of validity
  valid_to DATE, -- End of validity
  PRIMARY KEY (ent_code, level, valid_from)
);
-- @table delegation | Time-boxed substitute for approvals or receipts
CREATE TABLE delegation (
  delegation_id VARCHAR PRIMARY KEY, -- Substitution
  task VARCHAR NOT NULL CHECK (task IN ('APPROVAL','RECEIPT')), -- What the substitute does
  delegator_id VARCHAR NOT NULL REFERENCES person(person_id), -- Absent person
  delegate_id VARCHAR NOT NULL REFERENCES person(person_id), -- Substitute
  valid_from DATE NOT NULL, -- First day
  valid_to DATE NOT NULL, -- Last day
  named_by VARCHAR NOT NULL REFERENCES person(person_id), -- Absent person or direct manager
  status VARCHAR NOT NULL CHECK (status IN ('PROPOSED','ACCEPTED','ACTIVE','DECLINED','ENDED')), -- ACTIVE applies within the period only
  created_at TIMESTAMP NOT NULL, -- Named
  changed_at TIMESTAMP NOT NULL, -- Last change of state
  CHECK (delegator_id <> delegate_id AND valid_from <= valid_to)
);
-- @table fx_rate | Reference exchange rates used for limits and budgets
CREATE TABLE fx_rate (
  currency VARCHAR NOT NULL, -- Currency
  rate_date DATE NOT NULL, -- Rate date
  eur_per_unit DECIMAL(18,8) NOT NULL, -- EUR for one unit of currency
  PRIMARY KEY (currency, rate_date)
);
-- @table supplier | Read-only copy of the PSFT supplier master
CREATE TABLE supplier (
  supplier_id VARCHAR PRIMARY KEY, -- PSFT supplier ID
  name VARCHAR NOT NULL, -- Legal name
  country VARCHAR NOT NULL, -- Country
  state_province VARCHAR, -- State or province
  tax_id VARCHAR, -- VAT ID, GST number or EIN
  iban VARCHAR, -- Bank account on the PSFT master, read only
  currency VARCHAR NOT NULL, -- Order currency
  payment_terms_days INTEGER NOT NULL, -- Agreed payment term
  order_channel VARCHAR NOT NULL CHECK (order_channel IN ('CXML','PEPPOL','EMAIL')), -- How orders are sent
  charges_us_tax BOOLEAN NOT NULL, -- Supplier collects US sales tax in the ship-to state
  active BOOLEAN NOT NULL -- Usable for new orders
);
-- @table category | Purchase category with its default accounting and tax treatment
CREATE TABLE category (
  category_code VARCHAR PRIMARY KEY, -- Category
  name VARCHAR NOT NULL, -- Name
  supply_type VARCHAR NOT NULL CHECK (supply_type IN ('GOODS','SERVICES')), -- Goods or services
  treatment VARCHAR NOT NULL CHECK (treatment IN ('EXPENSE','ASSET','PREPAID')), -- Direct P&L, capitalised or deferred
  group_acct VARCHAR NOT NULL REFERENCES group_acct(group_acct), -- Default group account
  tax_category VARCHAR NOT NULL, -- Key into tax_rule
  place_of_supply VARCHAR NOT NULL CHECK (place_of_supply IN ('SITE','ENTITY')), -- Where the supply takes place for tax: at the delivery address or at the seat of the entity
  asset_class VARCHAR, -- PSFT asset profile when capitalised
  useful_life_months INTEGER, -- Depreciation period proposed to PSFT
  keywords VARCHAR -- Search terms for guided buying
);
-- @table tax_rule | Dated tax determination table. The key is the place; the rows of the most specific key apply, one per tax component
CREATE TABLE tax_rule (
  rule_id VARCHAR PRIMARY KEY, -- Rule
  place_country VARCHAR NOT NULL, -- Country where the supply takes place
  place_region VARCHAR NOT NULL, -- State or province where the supply takes place, * for any
  supplier_from VARCHAR NOT NULL, -- Country of the supplier, EU for another member state, OTHER for any other foreign country, * for any
  supplier_region VARCHAR NOT NULL, -- State or province of the supplier, * for any
  supply_type VARCHAR NOT NULL CHECK (supply_type IN ('GOODS','SERVICES','*')), -- Goods or services, * for both
  tax_category VARCHAR NOT NULL, -- Category key
  component VARCHAR NOT NULL CHECK (component IN ('VAT','GST','QST','HST','SALES')), -- Tax in the invoice line. GST is also the name in Singapore
  tax_code VARCHAR NOT NULL, -- PSFT tax code
  treatment VARCHAR NOT NULL CHECK (treatment IN ('INPUT','REVERSE_CHARGE','ACQUISITION','IMPORT','EXEMPT','SALES_TAX')), -- Tax mechanism
  rate DECIMAL(9,5) NOT NULL CHECK (rate >= 0), -- Rate in percent
  recoverable_pct DECIMAL(9,5) NOT NULL CHECK (recoverable_pct BETWEEN 0 AND 100), -- Share recoverable
  legal_ref VARCHAR NOT NULL, -- Legal basis shown to the accountant
  valid_from DATE NOT NULL, -- Start of validity
  valid_to DATE CHECK (valid_to >= valid_from), -- End of validity
  UNIQUE (place_country, place_region, supplier_from, supplier_region, supply_type, tax_category, component, valid_from)
);
-- @table posting_rule | Account determination; the row with the most conditions wins, * means any
CREATE TABLE posting_rule (
  rule_id VARCHAR PRIMARY KEY, -- Rule
  purpose VARCHAR NOT NULL CHECK (purpose IN ('ADVANCE','LOW_VALUE','PREPAID','ROUNDING','TAX_RECOVERABLE','TAX_DUE','PAYABLE')), -- What is posted
  ent_code VARCHAR NOT NULL, -- Entity
  line_kind VARCHAR NOT NULL CHECK (line_kind IN ('ASSET','EXPENSE','*')), -- Fixed asset or expense
  tax_code VARCHAR NOT NULL, -- Tax code
  treatment VARCHAR NOT NULL, -- Tax mechanism
  payment_type VARCHAR NOT NULL, -- Payment type
  group_acct VARCHAR NOT NULL REFERENCES group_acct(group_acct), -- Group account
  local_acct VARCHAR NOT NULL, -- Local account, * for the default of the group account in the entity
  UNIQUE (purpose, ent_code, line_kind, tax_code, treatment, payment_type)
);
-- @table policy | Company rules that change without a software release
CREATE TABLE policy (
  policy_key VARCHAR PRIMARY KEY, -- Rule name
  num_value DECIMAL(18,4) NOT NULL, -- Value
  description VARCHAR NOT NULL -- Meaning and unit
);

-- @domain Budget and commitments
-- @table budget | Annual budget per department or project
CREATE TABLE budget (
  budget_id VARCHAR PRIMARY KEY, -- Budget
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Entity holding the budget
  dimension VARCHAR NOT NULL CHECK (dimension IN ('DPTMT','PROJ')), -- Budget dimension
  code VARCHAR NOT NULL, -- DPTMT_CODE or PROJ_CODE
  fiscal_year INTEGER NOT NULL, -- Year
  amount_eur DECIMAL(18,2) NOT NULL, -- Approved budget
  overrun_policy VARCHAR NOT NULL CHECK (overrun_policy IN ('OVERRIDE','BLOCK')), -- Extra approval or hard stop
  UNIQUE (ent_code, dimension, code, fiscal_year)
);
-- @table commitment | Append-only budget movements; the balance per kind is the sum of its rows
CREATE TABLE commitment (
  commitment_id VARCHAR PRIMARY KEY, -- Movement
  budget_id VARCHAR NOT NULL REFERENCES budget(budget_id), -- Budget charged
  kind VARCHAR NOT NULL CHECK (kind IN ('PRE_ENCUMBRANCE','ENCUMBRANCE','ACTUAL')), -- Requested, ordered or invoiced
  doc_type VARCHAR NOT NULL, -- Source document type
  doc_id VARCHAR NOT NULL, -- Source document
  amount_eur DECIMAL(18,2) NOT NULL, -- Signed amount
  created_at TIMESTAMP NOT NULL -- Time of movement
);

-- @domain Contracts and catalogues
-- @table price_index | Published index that a rent or price clause may refer to
CREATE TABLE price_index (
  index_code VARCHAR PRIMARY KEY, -- Index, for example ILAT
  name VARCHAR NOT NULL, -- Full name
  publisher VARCHAR NOT NULL, -- Who publishes it
  source_url VARCHAR NOT NULL -- Official page with the values
);
-- @table index_value | Published value per quarter, never changed afterwards
CREATE TABLE index_value (
  index_code VARCHAR NOT NULL REFERENCES price_index(index_code), -- Index
  period VARCHAR NOT NULL, -- Quarter, for example 2026-Q2
  index_value DECIMAL(12,4) NOT NULL, -- Value
  published_on DATE NOT NULL, -- Date of publication
  recorded_by VARCHAR REFERENCES person(person_id), -- Accountant, empty for the first load
  PRIMARY KEY (index_code, period)
);
-- @table contract | Framework contract, long-term contract or change to a long-term contract
CREATE TABLE contract (
  contract_id VARCHAR PRIMARY KEY, -- Contract
  contract_type VARCHAR NOT NULL CHECK (contract_type IN ('FRAMEWORK','LONG_TERM','AMENDMENT')), -- Framework, long-term, or change to a long-term contract
  title VARCHAR NOT NULL, -- Title
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Contracting entity
  supplier_id VARCHAR NOT NULL REFERENCES supplier(supplier_id), -- Supplier
  owner_id VARCHAR NOT NULL REFERENCES person(person_id), -- Business owner
  category_code VARCHAR REFERENCES category(category_code), -- Category for scheduled instalments
  dptmt_code VARCHAR REFERENCES dptmt(dptmt_code), -- Department charged
  currency VARCHAR NOT NULL, -- Currency
  ceiling_amount DECIMAL(18,2) NOT NULL, -- Maximum contract value, the amount that is approved
  price_model VARCHAR NOT NULL CHECK (price_model IN ('FIXED','VARIABLE','INDEXED')), -- Fixed, by use, or tied to an index
  base_amount DECIMAL(18,2), -- Expected net amount per instalment, for an index at the base quarter
  range_pct DECIMAL(9,4), -- By use: accepted difference from the expected amount in percent
  index_code VARCHAR REFERENCES price_index(index_code), -- Index of the clause
  base_period VARCHAR, -- Base quarter of the clause
  first_revision DATE, -- First day with an adjusted amount, then once a year
  max_increase_pct DECIMAL(9,4), -- Highest yearly increase covered by the approval
  amends_contract_id VARCHAR REFERENCES contract(contract_id), -- Change: the contract it belongs to
  start_date DATE NOT NULL, -- Start
  end_date DATE NOT NULL, -- End
  notice_days INTEGER NOT NULL, -- Notice period for termination
  payment_type VARCHAR NOT NULL CHECK (payment_type IN ('STANDARD','RECURRING','DIRECT_DEBIT','CARD')), -- Payment type
  mandate_ref VARCHAR, -- Direct debit mandate
  ifrs16_scope BOOLEAN NOT NULL, -- Lease to be assessed under IFRS 16 by PSFT lease accounting
  terminated_to DATE, -- Last day after an early termination
  terminated_by VARCHAR REFERENCES person(person_id), -- Who terminated it
  status VARCHAR NOT NULL CHECK (status IN ('DRAFT','ACTIVE','ENDED','TERMINATED')) -- State. A contract ends on its end date and never renews itself
);
-- @table contract_schedule | Expected instalments of a long-term contract
CREATE TABLE contract_schedule (
  contract_id VARCHAR NOT NULL REFERENCES contract(contract_id), -- Contract
  seq INTEGER NOT NULL, -- Instalment number
  due_date DATE NOT NULL, -- Expected invoice date
  service_from DATE NOT NULL, -- Service period start
  service_to DATE NOT NULL, -- Service period end
  net_amount DECIMAL(18,2) NOT NULL, -- Expected net amount, recalculated when an index value is recorded
  status VARCHAR NOT NULL CHECK (status IN ('PLANNED','POSTED','CANCELLED')), -- State
  invoice_id VARCHAR, -- Matched invoice
  PRIMARY KEY (contract_id, seq)
);
-- @table catalogue | Product catalogue made available by a framework contract
CREATE TABLE catalogue (
  catalogue_id VARCHAR PRIMARY KEY, -- Catalogue
  contract_id VARCHAR NOT NULL REFERENCES contract(contract_id), -- Framework contract
  name VARCHAR NOT NULL, -- Name
  source VARCHAR NOT NULL CHECK (source IN ('MANUAL','API','PUNCHOUT')), -- Maintenance channel
  last_sync TIMESTAMP NOT NULL -- Last update
);
-- @table catalogue_item | Orderable item
CREATE TABLE catalogue_item (
  item_id VARCHAR PRIMARY KEY, -- Item
  catalogue_id VARCHAR NOT NULL REFERENCES catalogue(catalogue_id), -- Catalogue
  sku VARCHAR NOT NULL, -- Supplier article number
  name VARCHAR NOT NULL, -- Name
  category_code VARCHAR NOT NULL REFERENCES category(category_code), -- Category
  unit VARCHAR NOT NULL, -- Unit
  price DECIMAL(18,2) NOT NULL, -- Contract price, net
  currency VARCHAR NOT NULL, -- Currency
  lead_days INTEGER NOT NULL, -- Delivery time
  active BOOLEAN NOT NULL -- Visible to requesters
);
-- @table catalogue_change | Price or range change received from a supplier, released by a purchaser
CREATE TABLE catalogue_change (
  change_id VARCHAR PRIMARY KEY, -- Change
  item_id VARCHAR NOT NULL REFERENCES catalogue_item(item_id), -- Item
  old_price DECIMAL(18,2) NOT NULL, -- Current price
  new_price DECIMAL(18,2) NOT NULL, -- Proposed price
  source VARCHAR NOT NULL, -- API or manual
  status VARCHAR NOT NULL CHECK (status IN ('PROPOSED','ACCEPTED','REJECTED')), -- State
  decided_by VARCHAR REFERENCES person(person_id), -- Purchaser
  created_at TIMESTAMP NOT NULL -- Received
);

-- @domain Requisition, approval and sourcing
-- @table txn | One purchase from need to posting; groups all its documents
CREATE TABLE txn (
  txn_id VARCHAR PRIMARY KEY, -- Transaction
  title VARCHAR NOT NULL, -- Title
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Entity
  scenario VARCHAR, -- Test scenario code, empty for real purchases
  created_at TIMESTAMP NOT NULL -- Start
);
-- @table requisition | Purchase requisition
CREATE TABLE requisition (
  pr_id VARCHAR PRIMARY KEY, -- Requisition
  txn_id VARCHAR NOT NULL REFERENCES txn(txn_id), -- Transaction
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Buying entity
  requester_id VARCHAR NOT NULL REFERENCES person(person_id), -- Requester
  title VARCHAR NOT NULL, -- What is needed
  justification VARCHAR NOT NULL, -- Business reason
  channel VARCHAR NOT NULL CHECK (channel IN ('CATALOGUE','ONE_OFF','LONG_TERM')), -- Buying channel
  coding_basis VARCHAR NOT NULL CHECK (coding_basis IN ('DPTMT','PROJ')), -- Drives the approval route
  site_id VARCHAR NOT NULL REFERENCES site(site_id), -- Delivery address; decides on the tax of goods
  dptmt_code VARCHAR NOT NULL REFERENCES dptmt(dptmt_code), -- Department charged
  proj_code VARCHAR REFERENCES project(proj_code), -- Project charged
  supplier_id VARCHAR REFERENCES supplier(supplier_id), -- Proposed supplier
  contract_id VARCHAR REFERENCES contract(contract_id), -- Framework or long-term contract
  currency VARCHAR NOT NULL, -- Currency
  total_net DECIMAL(18,2) NOT NULL, -- Net total
  total_eur DECIMAL(18,2) NOT NULL, -- Net total in EUR that decides on the approval levels. For long-term contracts the maximum value
  payment_type VARCHAR NOT NULL CHECK (payment_type IN ('STANDARD','RECURRING','DIRECT_DEBIT','CARD')), -- Payment type
  advance_pct DECIMAL(9,4) NOT NULL, -- Advance payment in percent
  budget_id VARCHAR REFERENCES budget(budget_id), -- Budget checked
  budget_result VARCHAR CHECK (budget_result IN ('OK','OVER','NO_BUDGET','BLOCKED')), -- Result of the budget check, empty until then
  needed_by DATE, -- Wanted delivery date, for contracts the first day of service. Its year decides on the budget. Empty: as soon as possible
  replaces_pr_id VARCHAR REFERENCES requisition(pr_id), -- Earlier version that was sent back, withdrawn or rejected
  status VARCHAR NOT NULL CHECK (status IN ('SUBMITTED','PENDING_APPROVAL','SOURCING','AWARDED','APPROVED','ORDERING','ORDERED','REJECTED','SENT_BACK','WITHDRAWN','BUDGET_BLOCKED')), -- State
  created_at TIMESTAMP NOT NULL -- Created
);
-- @table requisition_line | Requisition line with accounting coding
CREATE TABLE requisition_line (
  pr_id VARCHAR NOT NULL REFERENCES requisition(pr_id), -- Requisition
  line_no INTEGER NOT NULL, -- Line
  description VARCHAR NOT NULL, -- Description
  category_code VARCHAR NOT NULL REFERENCES category(category_code), -- Category
  item_id VARCHAR REFERENCES catalogue_item(item_id), -- Catalogue item
  qty DECIMAL(18,3) NOT NULL CHECK (qty > 0), -- Quantity
  unit VARCHAR NOT NULL, -- Unit
  unit_price DECIMAL(18,2) NOT NULL CHECK (unit_price >= 0), -- Net unit price
  net_amount DECIMAL(18,2) NOT NULL, -- Net amount
  group_acct VARCHAR NOT NULL REFERENCES group_acct(group_acct), -- Group account
  local_acct VARCHAR NOT NULL, -- Local account
  PRIMARY KEY (pr_id, line_no)
);
-- @table cost_share | Split of a line over several departments or projects
CREATE TABLE cost_share (
  pr_id VARCHAR NOT NULL REFERENCES requisition(pr_id), -- Requisition
  line_no INTEGER NOT NULL, -- Line. A line without shares is charged to the requisition's own department and project
  share_no INTEGER NOT NULL, -- Share
  dptmt_code VARCHAR NOT NULL REFERENCES dptmt(dptmt_code), -- Department charged
  proj_code VARCHAR REFERENCES project(proj_code), -- Project charged
  pct DECIMAL(9,4) NOT NULL CHECK (pct > 0 AND pct <= 100), -- Share in percent. The shares of a line add up to 100
  budget_id VARCHAR REFERENCES budget(budget_id), -- Budget charged
  PRIMARY KEY (pr_id, line_no, share_no)
);
-- @table approval_step | One decision required in an approval route
CREATE TABLE approval_step (
  step_id VARCHAR PRIMARY KEY, -- Step
  pr_id VARCHAR NOT NULL REFERENCES requisition(pr_id), -- Requisition
  round INTEGER NOT NULL, -- Increases when a changed amount needs new approval
  seq INTEGER NOT NULL, -- Order in the route
  approver_id VARCHAR NOT NULL REFERENCES person(person_id), -- Approver by rule
  acting_id VARCHAR NOT NULL REFERENCES person(person_id), -- Approver or active substitute
  basis VARCHAR NOT NULL CHECK (basis IN ('DPTMT_HIERARCHY','PROJECT_OWNER','PROJECT_RUNTIME','PROJECT_LEVEL','COST_SHARE','BUDGET_OVERRIDE')), -- Why this person
  level INTEGER, -- Approval level this person covers, empty for chosen and budget approvers
  status VARCHAR NOT NULL CHECK (status IN ('WAITING','PENDING','APPROVED','REJECTED','CANCELLED')), -- State
  decided_at TIMESTAMP, -- Decision time
  comment VARCHAR -- Comment
);
-- @table rfq | Sourcing event
CREATE TABLE rfq (
  rfq_id VARCHAR PRIMARY KEY, -- Sourcing event
  pr_id VARCHAR NOT NULL REFERENCES requisition(pr_id), -- Requisition
  buyer_id VARCHAR NOT NULL REFERENCES person(person_id), -- Purchaser
  due_date DATE NOT NULL, -- Deadline
  status VARCHAR NOT NULL CHECK (status IN ('PREPARED','OPEN','BIDS_IN','AWARDED','CANCELLED')), -- State
  awarded_supplier_id VARCHAR REFERENCES supplier(supplier_id), -- Winner
  award_reason VARCHAR -- Justification kept for audit
);
-- @table rfq_bid | Supplier invited to a sourcing event and its offer
CREATE TABLE rfq_bid (
  rfq_id VARCHAR NOT NULL REFERENCES rfq(rfq_id), -- Sourcing event
  supplier_id VARCHAR NOT NULL REFERENCES supplier(supplier_id), -- Bidder
  net_amount DECIMAL(18,2), -- Offer, empty until received
  delivery_days INTEGER, -- Delivery time
  quality_score INTEGER, -- 0 to 100, scored by the purchaser
  PRIMARY KEY (rfq_id, supplier_id)
);

-- @domain Order and receipt
-- @table purchase_order | Purchase order
CREATE TABLE purchase_order (
  po_id VARCHAR PRIMARY KEY, -- Order
  txn_id VARCHAR NOT NULL REFERENCES txn(txn_id), -- Transaction
  pr_id VARCHAR NOT NULL REFERENCES requisition(pr_id), -- Requisition
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Entity
  supplier_id VARCHAR NOT NULL REFERENCES supplier(supplier_id), -- Supplier
  site_id VARCHAR NOT NULL REFERENCES site(site_id), -- Delivery address sent to the supplier
  buyer_id VARCHAR REFERENCES person(person_id), -- Purchaser, empty when created automatically
  currency VARCHAR NOT NULL, -- Currency
  total_net DECIMAL(18,2) NOT NULL, -- Net total
  payment_type VARCHAR NOT NULL CHECK (payment_type IN ('STANDARD','RECURRING','DIRECT_DEBIT','CARD')), -- Payment type
  payment_terms_days INTEGER NOT NULL, -- Payment term
  advance_pct DECIMAL(9,4) NOT NULL, -- Agreed advance
  status VARCHAR NOT NULL CHECK (status IN ('SENT','PARTLY_RECEIVED','RECEIVED','CLOSED')), -- State. CLOSED: ended before everything was delivered
  sent_at TIMESTAMP NOT NULL, -- Sent to supplier
  closed_by VARCHAR REFERENCES person(person_id), -- Who closed it early
  closed_at TIMESTAMP -- Closed early
);
-- @table po_line | Order line with quantities used for matching
CREATE TABLE po_line (
  po_id VARCHAR NOT NULL REFERENCES purchase_order(po_id), -- Order
  line_no INTEGER NOT NULL, -- Line
  description VARCHAR NOT NULL, -- Description
  category_code VARCHAR NOT NULL REFERENCES category(category_code), -- Category
  qty DECIMAL(18,3) NOT NULL, -- Ordered
  unit VARCHAR NOT NULL, -- Unit
  unit_price DECIMAL(18,2) NOT NULL, -- Net unit price
  net_amount DECIMAL(18,2) NOT NULL, -- Net amount
  group_acct VARCHAR NOT NULL REFERENCES group_acct(group_acct), -- Group account
  local_acct VARCHAR NOT NULL, -- Local account
  qty_received DECIMAL(18,3) NOT NULL, -- Received so far
  qty_invoiced DECIMAL(18,3) NOT NULL, -- Invoiced so far
  PRIMARY KEY (po_id, line_no)
);
-- @table receipt | Goods receipt or service confirmation
CREATE TABLE receipt (
  receipt_id VARCHAR PRIMARY KEY, -- Receipt
  po_id VARCHAR NOT NULL REFERENCES purchase_order(po_id), -- Order
  received_by VARCHAR NOT NULL REFERENCES person(person_id), -- Person confirming
  on_behalf_of VARCHAR REFERENCES person(person_id), -- Absent requester when a substitute confirms
  received_at TIMESTAMP NOT NULL, -- Date of delivery or service
  note VARCHAR -- Remark
);
-- @table receipt_line | Quantity received, negative for returns
CREATE TABLE receipt_line (
  receipt_id VARCHAR NOT NULL REFERENCES receipt(receipt_id), -- Receipt
  line_no INTEGER NOT NULL, -- Order line
  qty DECIMAL(18,3) NOT NULL, -- Quantity
  PRIMARY KEY (receipt_id, line_no)
);

-- @domain Invoice and posting
-- @table invoice | Supplier invoice, advance invoice, credit note or card charge
CREATE TABLE invoice (
  invoice_id VARCHAR PRIMARY KEY, -- Internal number
  txn_id VARCHAR NOT NULL REFERENCES txn(txn_id), -- Transaction
  doc_type VARCHAR NOT NULL CHECK (doc_type IN ('INVOICE','ADVANCE','CREDIT_NOTE','CARD_CHARGE')), -- Document type
  supplier_invoice_no VARCHAR NOT NULL, -- Supplier's number
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Entity
  supplier_id VARCHAR NOT NULL REFERENCES supplier(supplier_id), -- Supplier
  po_id VARCHAR REFERENCES purchase_order(po_id), -- Order
  contract_id VARCHAR REFERENCES contract(contract_id), -- Long-term contract
  contract_seq INTEGER, -- Instalment
  corrects_invoice_id VARCHAR REFERENCES invoice(invoice_id), -- Invoice corrected by a credit note
  issue_date DATE NOT NULL, -- Invoice date
  tax_point DATE NOT NULL, -- Day whose tax rates apply: as stated (BT-7), else delivery (BT-72), else end of the invoiced period, else invoice date
  due_date DATE NOT NULL, -- Calculated due date
  currency VARCHAR NOT NULL, -- Currency
  net_amount DECIMAL(18,2) NOT NULL, -- Net, negative for credit notes
  tax_charged DECIMAL(18,2) NOT NULL, -- Tax shown by the supplier
  gross_amount DECIMAL(18,2) NOT NULL, -- Gross
  advance_deducted DECIMAL(18,2) NOT NULL, -- Net advance deducted on a final invoice
  payable_amount DECIMAL(18,2) NOT NULL, -- Open amount passed to PSFT
  iban VARCHAR, -- Bank account printed on the invoice
  payment_type VARCHAR NOT NULL CHECK (payment_type IN ('STANDARD','RECURRING','DIRECT_DEBIT','CARD')), -- Payment type
  intake_channel VARCHAR NOT NULL CHECK (intake_channel IN ('APPROVED_PLATFORM','PEPPOL','EMAIL','CARD_FEED')), -- How it arrived
  status VARCHAR NOT NULL CHECK (status IN ('TO_CONFIRM','RECEIVED','EXCEPTION','READY','RELEASED','POSTED','REFUSED')), -- State
  service_by VARCHAR REFERENCES person(person_id), -- Contract by use: who checked the service and the quantity
  service_ok BOOLEAN, -- Contract by use: confirmed or not
  service_note VARCHAR, -- Contract by use: meter reading or what is wrong
  posted_by VARCHAR, -- Accountant or SYSTEM for automatic posting
  received_at TIMESTAMP NOT NULL, -- Arrival
  source_format VARCHAR NOT NULL CHECK (source_format IN ('UBL','CII','HYBRID_PDF','PAGE')), -- XML language, a PDF with embedded XML, or PAGE for a PDF, scan or photo without data
  source_profile VARCHAR NOT NULL, -- Rule set named by the supplier, such as XRechnung 3.0. For PAGE: how the page was read
  source_file BYTEA NOT NULL, -- Original file, byte for byte. Target: key of the file in the object storage
  source_sha256 VARCHAR NOT NULL -- Fingerprint of the original
);
-- @table invoice_reading | PDF, scan or photo of an invoice with the values proposed by the system and confirmed by an accountant
CREATE TABLE invoice_reading (
  reading_id VARCHAR PRIMARY KEY, -- Internal number of the page or file
  txn_id VARCHAR REFERENCES txn(txn_id), -- Transaction, once an order or contract is known
  ent_code VARCHAR REFERENCES ent(ent_code), -- Entity of the transaction. Empty: all accountants see the page
  source_file BYTEA NOT NULL, -- Original file, byte for byte. Target: key of the file in the object storage
  source_sha256 VARCHAR NOT NULL, -- Fingerprint of the original. The same file is accepted only once unless it was returned
  channel VARCHAR NOT NULL CHECK (channel IN ('APPROVED_PLATFORM','PEPPOL','EMAIL','CARD_FEED')), -- How it arrived
  method VARCHAR NOT NULL CHECK (method IN ('TEXT','OCR','NONE')), -- Text in the PDF, text recognition, or nothing readable
  proposal VARCHAR NOT NULL, -- JSON: value, confidence and place on the page for each field
  confirmed VARCHAR, -- JSON: values confirmed by the accountant. They count as the content of the invoice
  second_person BOOLEAN NOT NULL, -- True when the accountant typed the supplier, the bank account, the currency, an amount, the document type, the order or the contract number. Another accountant then releases the invoice
  status VARCHAR NOT NULL CHECK (status IN ('RECEIVED','OPEN','CONFIRMED','RETURNED')), -- Progress
  invoice_id VARCHAR REFERENCES invoice(invoice_id), -- Resulting invoice
  received_at TIMESTAMP NOT NULL, -- Arrival
  checked_by VARCHAR REFERENCES person(person_id), -- Accountant who compared the page
  checked_at TIMESTAMP -- Time of the comparison
);
-- @table invoice_line | Invoice line, coded and matched on its own
CREATE TABLE invoice_line (
  invoice_id VARCHAR NOT NULL REFERENCES invoice(invoice_id), -- Invoice
  line_no INTEGER NOT NULL, -- Line
  po_line_no INTEGER, -- Order line
  description VARCHAR NOT NULL, -- Description
  category_code VARCHAR NOT NULL REFERENCES category(category_code), -- Category
  qty DECIMAL(18,3) NOT NULL, -- Quantity
  unit_price DECIMAL(18,2) NOT NULL, -- Net unit price
  net_amount DECIMAL(18,2) NOT NULL, -- Net amount
  tax_charged_rate DECIMAL(9,5) NOT NULL, -- Rate shown by the supplier. Several taxes on one line are added up, for example GST and QST. The split per tax is in invoice_tax
  group_acct VARCHAR NOT NULL REFERENCES group_acct(group_acct), -- Group account
  local_acct VARCHAR NOT NULL, -- Local account
  PRIMARY KEY (invoice_id, line_no)
);
-- @table invoice_tax | Tax determined per line and component
CREATE TABLE invoice_tax (
  invoice_id VARCHAR NOT NULL REFERENCES invoice(invoice_id), -- Invoice
  line_no INTEGER NOT NULL, -- Line
  component VARCHAR NOT NULL CHECK (component IN ('VAT','GST','QST','HST','SALES')), -- VAT, GST, QST, HST or SALES
  tax_code VARCHAR NOT NULL, -- Tax code
  treatment VARCHAR NOT NULL, -- Mechanism, including USE_TAX
  rate DECIMAL(9,5) NOT NULL, -- Rate
  base_amount DECIMAL(18,2) NOT NULL, -- Base
  tax_amount DECIMAL(18,2) NOT NULL, -- Tax by rule
  charged_amount DECIMAL(18,2) NOT NULL, -- Share of the tax shown on the invoice
  recoverable_pct DECIMAL(9,5) NOT NULL, -- Share recoverable by rule
  recoverable_amount DECIMAL(18,2) NOT NULL, -- Deducted. Never more than the tax shown, unless self-assessed
  legal_ref VARCHAR NOT NULL, -- Legal basis
  PRIMARY KEY (invoice_id, line_no, component)
);
-- @table invoice_exception | Reason why an invoice cannot be posted yet
CREATE TABLE invoice_exception (
  exception_id VARCHAR PRIMARY KEY, -- Exception
  invoice_id VARCHAR NOT NULL REFERENCES invoice(invoice_id), -- Invoice
  kind VARCHAR NOT NULL CHECK (kind IN ('PRICE','QUANTITY','DUPLICATE','BANK_MISMATCH','TAX_MISMATCH','TAX_REVIEW','AMOUNT','CEILING','SETTLEMENT','NO_APPROVAL','SERVICE')), -- Type
  detail VARCHAR NOT NULL, -- Explanation
  owner_role VARCHAR NOT NULL CHECK (owner_role IN ('PURCHASER','ACCOUNTANT')), -- Role that must act
  status VARCHAR NOT NULL CHECK (status IN ('OPEN','ACCEPTED','REFUSED')), -- State
  resolved_by VARCHAR REFERENCES person(person_id), -- Person
  resolution VARCHAR -- Reason given
);
-- @table advance_settlement | Advance consumed by a final invoice
CREATE TABLE advance_settlement (
  advance_invoice_id VARCHAR NOT NULL REFERENCES invoice(invoice_id), -- Advance invoice
  final_invoice_id VARCHAR NOT NULL REFERENCES invoice(invoice_id), -- Final invoice
  net_amount DECIMAL(18,2) NOT NULL, -- Net amount deducted
  PRIMARY KEY (advance_invoice_id, final_invoice_id)
);
-- @table posting_line | Proposed journal line sent to PSFT, in local and group accounts
CREATE TABLE posting_line (
  invoice_id VARCHAR NOT NULL REFERENCES invoice(invoice_id), -- Invoice
  seq INTEGER NOT NULL, -- Line
  side VARCHAR NOT NULL CHECK (side IN ('D','C')), -- Debit or credit
  local_acct VARCHAR NOT NULL, -- Local account
  group_acct VARCHAR NOT NULL REFERENCES group_acct(group_acct), -- Group account
  dptmt_code VARCHAR, -- Department
  proj_code VARCHAR, -- Project
  amount DECIMAL(18,2) NOT NULL CHECK (amount >= 0), -- Amount in document currency
  text VARCHAR NOT NULL, -- Posting text
  PRIMARY KEY (invoice_id, seq)
);
-- @table asset_candidate | Capitalised line handed to the PSFT asset register
CREATE TABLE asset_candidate (
  asset_id VARCHAR PRIMARY KEY, -- Candidate
  invoice_id VARCHAR NOT NULL REFERENCES invoice(invoice_id), -- Invoice
  line_no INTEGER NOT NULL, -- Line
  ent_code VARCHAR NOT NULL REFERENCES ent(ent_code), -- Entity
  asset_class VARCHAR NOT NULL, -- Asset profile
  description VARCHAR NOT NULL, -- Description
  cost DECIMAL(18,2) NOT NULL, -- Acquisition cost
  currency VARCHAR NOT NULL, -- Currency
  in_service_date DATE NOT NULL, -- Start of depreciation
  useful_life_months INTEGER NOT NULL -- Depreciation period
);
-- @table deferral | Monthly release of a prepaid expense
CREATE TABLE deferral (
  invoice_id VARCHAR NOT NULL REFERENCES invoice(invoice_id), -- Invoice
  period VARCHAR NOT NULL, -- Month, YYYY-MM
  amount DECIMAL(18,2) NOT NULL, -- Amount released
  group_acct VARCHAR NOT NULL REFERENCES group_acct(group_acct), -- Expense account
  PRIMARY KEY (invoice_id, period)
);
-- @table outbound_message | Transactional outbox to other systems
CREATE TABLE outbound_message (
  message_id VARCHAR PRIMARY KEY, -- Message and idempotency key
  txn_id VARCHAR NOT NULL REFERENCES txn(txn_id), -- Transaction
  target VARCHAR NOT NULL CHECK (target IN ('PSFT','KYRIBA','SUPPLIER','APPROVED_PLATFORM')), -- Receiving system
  message_type VARCHAR NOT NULL, -- Message type
  ref_id VARCHAR NOT NULL, -- Source document
  payload VARCHAR NOT NULL, -- JSON payload
  status VARCHAR NOT NULL CHECK (status IN ('QUEUED','SENT','CONFIRMED','FAILED')), -- SENT is final where the receiver does not answer
  attempts INTEGER NOT NULL DEFAULT 0, -- How often it was sent
  error VARCHAR, -- Last refusal by the receiver, in its words
  created_at TIMESTAMP NOT NULL, -- Created
  sent_at TIMESTAMP, -- Last sent
  answered_at TIMESTAMP -- Last answer
);
-- @table psft_voucher | What PSFT reported back about a posted invoice
CREATE TABLE psft_voucher (
  invoice_id VARCHAR PRIMARY KEY REFERENCES invoice(invoice_id), -- Invoice
  message_id VARCHAR NOT NULL REFERENCES outbound_message(message_id), -- Message that PSFT accepted
  business_unit VARCHAR NOT NULL, -- PSFT business unit
  voucher_id VARCHAR NOT NULL, -- Voucher number in PSFT
  confirmed_at TIMESTAMP NOT NULL, -- Received
  payment_status VARCHAR NOT NULL CHECK (payment_status IN ('NONE','OPEN','PAID')), -- As reported by PSFT; NONE for a card purchase, which the card statement settles
  paid_on DATE, -- Payment date reported by PSFT
  UNIQUE (business_unit, voucher_id),
  CHECK ((payment_status = 'PAID') = (paid_on IS NOT NULL))
);

-- @domain Audit, control and AI
-- @table event_log | Append-only, hash-chained record of every action
CREATE TABLE event_log (
  seq BIGINT PRIMARY KEY, -- Position in the chain
  occurred_at TIMESTAMP NOT NULL, -- Time
  actor_id VARCHAR NOT NULL, -- Pseudonym of the person (person.log_id), SYSTEM or the supplier ID
  actor_role VARCHAR NOT NULL, -- Role used
  action VARCHAR NOT NULL, -- What happened
  txn_id VARCHAR, -- Transaction
  doc_id VARCHAR, -- Document
  process_id VARCHAR, -- BPMN process
  node_id VARCHAR, -- BPMN step
  detail VARCHAR NOT NULL, -- JSON details with pseudonyms. For a typed text only its salted fingerprint
  prev_hash VARCHAR NOT NULL, -- Hash of the previous entry
  hash VARCHAR NOT NULL UNIQUE -- SHA-256 over this entry and prev_hash
);
-- @table event_text | Texts typed by people, kept beside the log so that they can be deleted without breaking the chain
CREATE TABLE event_text (
  seq BIGINT NOT NULL, -- Log entry
  field VARCHAR NOT NULL, -- Name of the detail, for example comment or reason
  salt VARCHAR NOT NULL, -- Random value. Without it nobody can guess a deleted text from its fingerprint
  text VARCHAR NOT NULL, -- What the person wrote
  PRIMARY KEY (seq, field)
);
-- @table ledger_anchor | Hourly seal: proof that the event log existed in this form
CREATE TABLE ledger_anchor (
  anchor_hour TIMESTAMP PRIMARY KEY, -- Start of the sealed hour, UTC. Entries of earlier hours that were not yet sealed are included
  first_seq BIGINT NOT NULL UNIQUE, -- First entry covered, the one after the previous seal
  last_seq BIGINT NOT NULL UNIQUE CHECK (last_seq >= first_seq), -- Last entry covered
  root_hash VARCHAR NOT NULL, -- Merkle root of the covered entries
  sealed_at TIMESTAMP NOT NULL -- Time of sealing
);
-- @table ledger_timestamp | Outside proof of the time of a seal. A row of its own, because the token arrives after the seal and seals never change. Empty in the prototype
CREATE TABLE ledger_timestamp (
  anchor_hour TIMESTAMP PRIMARY KEY REFERENCES ledger_anchor(anchor_hour), -- Seal
  provider VARCHAR NOT NULL, -- Qualified trust service provider
  token BYTEA NOT NULL, -- RFC 3161 token over the Merkle root
  received_at TIMESTAMP NOT NULL -- Arrival of the token
);
-- @table reminder | Reminders for open steps and notice dates
CREATE TABLE reminder (
  reminder_id VARCHAR PRIMARY KEY, -- Reminder
  txn_id VARCHAR REFERENCES txn(txn_id), -- Transaction with the open step
  contract_id VARCHAR REFERENCES contract(contract_id), -- Contract, for NOTICE only
  person_id VARCHAR NOT NULL REFERENCES person(person_id), -- Who is reminded or informed
  kind VARCHAR NOT NULL CHECK (kind IN ('REMINDER','ESCALATION','NOTICE')), -- To the person who must act, to the manager, or before the notice date of a contract
  process_id VARCHAR NOT NULL, -- BPMN process
  node_id VARCHAR NOT NULL, -- BPMN step that waits
  waiting_since TIMESTAMP NOT NULL, -- Since when the step is open, for NOTICE the last day for the notice
  created_at TIMESTAMP NOT NULL, -- Created
  UNIQUE (txn_id, person_id, kind, node_id, waiting_since),
  UNIQUE (contract_id, person_id, waiting_since),
  CHECK ((kind = 'NOTICE') = (contract_id IS NOT NULL) AND (txn_id IS NULL) = (contract_id IS NOT NULL))
);
-- @table control_alert | Finding of an automatic control, reviewed by supervision
CREATE TABLE control_alert (
  alert_id VARCHAR PRIMARY KEY, -- Alert
  rule VARCHAR NOT NULL, -- Control
  severity VARCHAR NOT NULL CHECK (severity IN ('LOW','MEDIUM','HIGH')), -- Severity
  txn_id VARCHAR, -- Transaction
  detail VARCHAR NOT NULL, -- Finding
  status VARCHAR NOT NULL CHECK (status IN ('OPEN','REVIEWED')), -- State
  reviewed_by VARCHAR REFERENCES person(person_id), -- Reviewer
  conclusion VARCHAR, -- Review result
  created_at TIMESTAMP NOT NULL -- Raised
);
-- @table ai_suggestion | Every AI proposal with the human decision on it
CREATE TABLE ai_suggestion (
  suggestion_id VARCHAR PRIMARY KEY, -- Suggestion
  kind VARCHAR NOT NULL, -- Use case
  model VARCHAR NOT NULL, -- Model and version
  input_text VARCHAR NOT NULL, -- Input
  output_json VARCHAR NOT NULL, -- Proposal with reasons
  confidence DECIMAL(5,4) NOT NULL, -- 0 to 1
  person_id VARCHAR REFERENCES person(person_id), -- User
  outcome VARCHAR NOT NULL CHECK (outcome IN ('PROPOSED','ACCEPTED','CHANGED')), -- What the person did with it. PROPOSED: not used so far
  created_at TIMESTAMP NOT NULL -- Created
);

-- @table request_key | Requests already carried out, so that a second click or a repetition after a lost connection changes nothing. Kept for one day
CREATE TABLE request_key (
  request_key VARCHAR PRIMARY KEY, -- Random key the browser gives to each request
  person_id VARCHAR NOT NULL REFERENCES person(person_id), -- Who sent it
  path VARCHAR NOT NULL, -- Address of the request
  answer VARCHAR, -- First answer in JSON, empty when it had no content of its own
  created_at TIMESTAMP NOT NULL -- Received, real time
);

-- @domain Link to the process engine
-- @table process_command | Order to the process engine, written in the same transaction as the business change
CREATE TABLE process_command (
  seq BIGINT PRIMARY KEY, -- Order of sending
  business_key VARCHAR NOT NULL, -- Purchase, finding or run; sent one after the other per key
  action VARCHAR NOT NULL CHECK (action IN ('START','COMPLETE','SIGNAL','ASSIGN','CANCEL')), -- Start a process, finish a person's step, report an outside event, hand a step to another person, end a process early
  process_id VARCHAR NOT NULL, -- BPMN process
  node_id VARCHAR, -- BPMN step, empty for a start
  assignee_id VARCHAR, -- Approver whose step is finished
  variables VARCHAR NOT NULL, -- JSON values for the process
  target_id VARCHAR, -- Task or waiting place found in the engine, stored before sending
  status VARCHAR NOT NULL CHECK (status IN ('QUEUED','DONE','FAILED')), -- State
  created_at TIMESTAMP NOT NULL -- Created
);
-- @table process_step | Automatic step already carried out, so that a repeated job has no second effect
CREATE TABLE process_step (
  job_id VARCHAR PRIMARY KEY, -- Job of the process engine
  process_id VARCHAR NOT NULL, -- BPMN process
  node_id VARCHAR NOT NULL, -- BPMN step
  result VARCHAR NOT NULL, -- JSON values returned to the process
  created_at TIMESTAMP NOT NULL -- Done
);
