# Integrations

## The whole in one picture

| Partner | Direction | Content | When | Way |
| --- | --- | --- | --- | --- |
| HRTB | In | People, DPTMT_CODE, manager, ENT, absence | Every night and on change | API or file |
| PSFT | In | Suppliers with bank account and terms, accounts, projects, budgets, rates | Every night, suppliers hourly | Read-only view or API |
| PSFT | Out | Voucher, accounting lines, payment data, assets, prepaid schedule | After posting | Staging tables |
| PSFT | In | Voucher number, errors, payment status | Hourly | Read-only view |
| KYRIBA | Out | Expected payment: ENT, date, amount, currency, method | After posting | File or API |
| Approved e-invoicing platform | Both | Invoices in, status out | Continuous | Platform API |
| Suppliers | Both | Orders, catalogue prices, offers | On event | API, PunchOut, Peppol, email with PDF |
| Card provider | In | Card transactions | Daily | File |
| Rates | In | Daily currency rates | Daily | From PSFT, so both systems use the same rate |

General rule: every message has a unique key. If a message is sent twice, the receiver recognises it.

## Who owns which data

| Data | Master | In this system |
| --- | --- | --- |
| Supplier, bank account, payment term | PSFT | Read-only copy. A different bank account on an invoice stops it |
| GROUP_ACCTS, LOCAL_ACCTS and their mapping | PSFT | Read-only copy |
| Person, manager, department | HRTB | Read-only copy |
| Budget | PSFT or the planning system, to be decided | Copy plus own commitments |
| Requisition, contract, order, receipt, invoice check | P2P system | Master |
| Voucher, payment, asset, depreciation, ledger | PSFT | Only the reference |
| Cash position | KYRIBA | None |

## PSFT: voucher

PeopleSoft's Voucher Build reads vouchers from staging tables and turns them into real vouchers ([Oracle](https://docs.oracle.com/cd/F46511_01/fscm92pbr41/eng/fscm/fapy/UnderstandingVoucherBuildProcessing-9f7138.html)). The P2P system fills these tables. It never writes to the final voucher tables.

| Staging table | Filled from | Main fields |
| --- | --- | --- |
| `VCHR_HDR_STG` | `invoice` | `BUSINESS_UNIT`, `VCHR_BLD_KEY` = invoice key, `INVOICE_ID`, `INVOICE_DT`, `VENDOR_ID`, `GROSS_AMT`, `TXN_CURRENCY_CD` |
| `VCHR_LINE_STG` | `invoice_line` | `VOUCHER_LINE_NUM`, `DESCR`, `MERCHANDISE_AMT` |
| `VCHR_DIST_STG` | `posting_line` | `ACCOUNT` = LOCAL_ACCT, `ALTACCT` = GROUP_ACCT, `DEPTID`, `PROJECT_ID`, amount |
| `VCHR_PYMNT_STG` | `invoice`, `contract` | Due date, payment method, amount, hold |

The field list is a proposal. It must be checked against COMP's PSFT version and configuration. Two points need a decision by the PSFT team:

- **Which account is which.** The proposal uses the local account as `ACCOUNT` and the group account as `ALTACCT`. If COMP has set this up the other way round, only the mapping changes.
- **Who calculates tax.** The P2P system sends finished tax amounts per line. PSFT must accept them and not calculate again.
- **Which accounts.** The table `posting_rule` holds the accounts for tax, payables, advances, prepaid expenses and rounding, per entity, tax code and payment type. A change is a data change, not a software release. The local tax accounts must agree with the tax codes in PSFT.

### Payment types

| Type | Voucher in PSFT | Paid by |
| --- | --- | --- |
| Standard, recurring | Normal voucher with due date | PSFT pay cycle |
| Direct debit | Voucher with method direct debit and mandate | Supplier collects. PSFT records it |
| Card | Posting against the card clearing account | Monthly card statement |
| Advance | Prepayment voucher against account 409100 | PSFT pay cycle |
| Final invoice after advance | Voucher for the rest. The advance is deducted | PSFT pay cycle |
| Annual service paid in advance | Voucher to prepaid expense 486000, with a monthly release schedule | PSFT pay cycle. PSFT releases the expense month by month |
| Credit note | Negative voucher with reference | Netted by PSFT |

### Assets

An item to be capitalised leaves as an asset record with class, cost and useful life. PSFT loads it with the Transaction Loader ([Oracle](https://docs.oracle.com/en/applications/peoplesoft/financials-and-supply-chain-management/9.2.057/asset-lifecycle-management-fundamentals/running-transaction-loader.html)). Its tables are `INTFC_FIN` and `INTFC_PHY_A` ([State of Minnesota training guide](https://mn.gov/mmb-stat/documents/swift/training/trainingguides/swift-am-inter9-load-assets-into-am.pdf)). PSFT calculates depreciation.

### Leases

Contracts marked for IFRS 16 send `LEASE_CHANGE` with contract, start date and new amount when an index value changes the instalments. PSFT or group accounting recalculates the lease. The interface to the lease module has to be agreed with COMP.

### Orders and budgets

- **Orders stay in the P2P system.** An Oracle support answer quoted in the user forum calls the usual load of external orders unsupported ([Oracle community](https://community.oracle.com/mosc/discussion/4501371/peoplesoft-purchasing-loading-purchase-orders-from-third-party)). The voucher carries the order number as information.
- **One system checks the budget.** PSFT offers Commitment Control for the same purpose ([Oracle](https://docs.oracle.com/en/applications/peoplesoft/financials-and-supply-chain-management/9.2.056/peoplesoft-commitment-control/commitment-accounting.html)). If COMP already uses it, both must not reserve the same amount. This is an open point.

### Errors

```mermaid
stateDiagram-v2
  [*] --> QUEUED: written with the posting
  QUEUED --> SENT: loaded into staging
  SENT --> CONFIRMED: voucher number returned
  SENT --> FAILED: PSFT reports an error
  FAILED --> QUEUED: corrected and sent again
```

Every day a comparison lists all posted invoices without a voucher number and all vouchers from this source without an invoice.

## KYRIBA

One message per invoice after posting: ENT, due date, amount, currency, method and mandate. It improves the cash forecast. It is never an order to pay. If PSFT already sends open vouchers to KYRIBA, only orders and contract instalments should come from here. Otherwise the same payment appears twice.

## HRTB

- The nightly import brings people, managers and departments. The route is calculated when the requisition is submitted and is then fixed for that requisition.
- If an approver leaves or moves, open steps go to the new manager and the change is logged.
- HRTB also delivers a **pseudonym** per person for the event log, for example `HR-7F3K2Q`. HRTB alone creates it. It is not random. COMP decided this on 26 December 2026, and the project owner is responsible for it. It never changes and is never given to another person. The import refuses a missing, changed or doubly used pseudonym, and the database blocks a later change.
- The import stops and raises a finding if a manager chain has a loop or ends early, or if more than 5 % of people changed. The 5 % is a proposal.
- Approval levels are not HR data. They are maintained in this system with two-person release.

## Suppliers and catalogues

| Way | For | How prices are controlled |
| --- | --- | --- |
| API | Large vendors with an interface | The system fetches prices. Small increases pass, larger ones need a purchaser |
| Manual | Small vendors | A purchaser edits or imports a list |
| PunchOut | Vendors with a large shop | The basket comes back as a requisition. PunchOut is described in cXML ([SAP](https://help.sap.com/docs/business-network-for-supply-chain/cxml-solutions/developing-punchout-site)). Not in the prototype |

## E-invoicing

The internal format follows the European standard EN 16931. All channels lead into the same check.

| Source | Format | Prototype |
| --- | --- | --- |
| French approved platform | UBL, CII or Factur-X | All three |
| German suppliers | XRechnung, ZUGFeRD | XRechnung in UBL and CII, ZUGFeRD from version 2 |
| Peppol | UBL | Yes |
| Canada, USA, others | PDF or supplier portal | PDF, scan or photo. The system proposes the values, an accountant confirms them |

### How a file is read

1. The system recognises the format from the file itself: UBL, CII, or a PDF with embedded XML. Factur-X and ZUGFeRD are the same format under a French and a German name.
2. In a PDF, only the embedded XML counts. The German finance ministry says the structured part is the leading one ([BMF, 15 October 2024](https://www.bundesfinanzministerium.de/Content/DE/Downloads/BMF_Schreiben/Steuerarten/Umsatzsteuer/Umsatzsteuer-Anwendungserlass/2024-10-15-obligatorische-elektronische-rechnung.pdf?__blob=publicationFile)).
3. The sums are checked: lines, allowances and charges against the net amount, tax per rate, total. Net plus tax may differ from the total by one cent: the system pays the stated total and books the cent as rounding. An invoice with a larger difference goes back to the supplier.
4. The buyer's VAT ID must belong to the ENT that ordered. Otherwise the ENT could not deduct the tax.
5. The original file is stored byte for byte with its SHA-256 fingerprint. **Download original** in the prototype returns exactly this file.

| Refused | Reason |
| --- | --- |
| Profiles MINIMUM and BASIC WL | They carry no invoice lines. Germany does not accept them as e-invoices ([BMF, 15 October 2025](https://www.bundesfinanzministerium.de/Content/DE/Downloads/BMF_Schreiben/Steuerarten/Umsatzsteuer/Umsatzsteuer-Anwendungserlass/2025-10-15-einfuehrung-obligatorische-e-rechnung.pdf?__blob=publicationFile&v=5)) |
| ZUGFeRD 1.0 | Older than the European standard |
| PDF with a password, or with more than one invoice file inside | Not readable or not clear |
| Self-billed invoices | The buyer writes them. They are not part of the scope |
| Files above 5 MB, XML with a DOCTYPE | Protection against attacks |

An invoice that says a part is already paid stops for the accountant, because this system pays the full amount. A discount on the whole invoice becomes an own line. Without a reference to an order line, the purchaser decides.

The prototype checks the sums, not every rule of the standard. In operation, the open-source validator of KoSIT ([GitHub](https://github.com/itplr-kosit/validator)) runs before this step and checks all of them. Generated demo invoices pass it. The PDFs of the demo suppliers carry the data correctly, but are not complete PDF/A-3 files.

### Invoices without embedded data

Canada and the USA have no general duty to send e-invoices, so many invoices arrive as a plain PDF, a scan or a photo. They take one more process, [Invoice without embedded data](04-processes-and-roles.md#invoice-without-embedded-data), before the normal invoice check.

1. The system reads the words. A PDF usually contains its text. For a scan or photo, the system first removes grain and shadows, then Tesseract recognises the text. No page leaves the system.
2. It proposes number, date, supplier, order, amounts, tax and lines. Each value has a confidence and a place on the page. What was not found stays empty.
3. An accountant sees the page beside the values, with uncertain ones marked, corrects them and confirms. Or the page goes back to the supplier with a reason. **No invoice exists before this step.**
4. The confirmed values then pass the same checks as an e-invoice: sums, duplicate, bank account, order, receipt and tax.

| Control | Rule |
| --- | --- |
| Typed amounts | If the accountant changes the supplier, bank account, currency, net, tax or total, **another accountant** releases the invoice. It is never released automatically |
| Same file | Accepted once. Again only after it was returned |
| Bank account | Compared with the supplier master as always. If the page mentions an account that was not read, a hint appears |
| Page without a known order | Every accountant sees it, because no ENT is known yet |
| Evidence | The original file, the proposal and the confirmed values stay unchanged. The log names each corrected field, of a bank account only the last four characters |
| Canada | A hint appears when the supplier's GST or QST number is missing from CAD 100. From CAD 500 the accountant is asked to check our name, terms and description ([SOR/91-45](https://laws-lois.justice.gc.ca/eng/regulations/SOR-91-45/FullText.html), [Revenu Québec](https://www.revenuquebec.ca/en/businesses/consumption-taxes/gsthst-and-qst/collecting-gst-and-qst/preparing-invoices/)) |
| Germany and France | A hint asks for an e-invoice when both sides are in the same country |

Limits: 5 MB and 20 pages per file. The choice of Tesseract and the measured results are in the [Framework evaluation](02-framework-evaluation.md#text-recognition).

Oracle offers its own French e-invoicing functions in PeopleSoft ([Oracle blog](https://blogs.oracle.com/peoplesoft/managing-france-e-invoicing-in-peoplesoft)). Decide on one entry point. The recommendation is that the platform delivers to the P2P system, because the check against order and receipt happens here. PSFT then only receives checked vouchers.
