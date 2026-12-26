# Integrations

## The whole in one picture

| Partner | Direction | Content | When | Way |
| --- | --- | --- | --- | --- |
| HRTB | In | People, DPTMT_CODE, manager, ENT, absence | Every night and on change | API or file |
| PSFT | In | Suppliers with bank account and terms, accounts, projects, budgets, rates | Every night, suppliers hourly | Read-only view or API |
| PSFT | Out | Voucher, accounting lines, payment data, assets, prepaid schedule | After posting | Staging tables |
| PSFT | In | Voucher number, errors, payment status | Number and errors hourly, comparison and payment status daily | Read-only view |
| KYRIBA | Out | Expected payment: ENT, date, amount, currency, method, mandate | After the voucher number | File or API |
| Approved e-invoicing platform | Both | Invoices in, status out | Continuous | Platform API |
| Suppliers | Both | Orders, catalogue prices, offers | On event | API, PunchOut, Peppol, email with PDF |
| Card provider | In | Card transactions | Daily | File, see [Card and rates](#card-and-rates) |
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

| Staging table | Filled from | Fields sent |
| --- | --- | --- |
| all four | `ent`, `invoice` | `BUSINESS_UNIT` of the entity, `VCHR_BLD_KEY` = invoice key |
| `VCHR_HDR_STG` | `invoice` | `INVOICE_ID`, `INVOICE_DT`, `VENDOR_ID`, `GROSS_AMT`, `TXN_CURRENCY_CD` |
| `VCHR_LINE_STG` | `invoice_line` | `VOUCHER_LINE_NUM`, `DESCR`, `MERCHANDISE_AMT`, `PO_ID` as information |
| `VCHR_DIST_STG` | `posting_line` | `DISTRIB_LINE_NUM`, `ACCOUNT` = LOCAL_ACCT, `ALTACCT` = GROUP_ACCT, `DEPTID`, `PROJECT_ID`, `MONETARY_AMOUNT`, credit negative |
| `VCHR_PYMNT_STG` | `invoice` | `PYMNT_CNT`, `SCHEDULED_PAY_DT`, `PYMNT_GROSS_AMT` = amount payable, `PYMNT_METHOD`, `PYMNT_HOLD`. No row for card purchases, they are already paid |

The message also has a section `p2p` with facts for which we know no staging field: amount payable, mandate of a direct debit, the mark for a lease review, tax per line and component with rate and deductible part, and the monthly release schedule of a prepaid expense. The PSFT team maps them to fields or to a second interface.

Amounts travel as text with two decimals, for example `"1200.00"`, so that no program rounds them on the way. The voucher carries the currency of the invoice. PSFT converts it with its own rate.

The field list is a proposal. It must be checked against COMP's PSFT version and configuration. The local account is the main account (`ACCOUNT`), the group account the alternative one, as COMP decided. Three points need an answer from the PSFT team:

- **Who books the payable.** The lines sent here are complete: expense, tax and payable, in balance. If Voucher Build creates the payable line itself, that line must be left out.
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

An item to be capitalised leaves as an asset record with class, cost and useful life, as soon as the voucher number is known. The record names that number. PSFT loads it with the Transaction Loader ([Oracle](https://docs.oracle.com/en/applications/peoplesoft/financials-and-supply-chain-management/9.2.057/asset-lifecycle-management-fundamentals/running-transaction-loader.html)). Its tables are `INTFC_FIN` and `INTFC_PHY_A` ([State of Minnesota training guide](https://mn.gov/mmb-stat/documents/swift/training/trainingguides/swift-am-inter9-load-assets-into-am.pdf)). PSFT calculates depreciation.

### Leases

Contracts marked for IFRS 16 send `LEASE_CHANGE` with contract, start date and new amount when an index value changes the instalments. PSFT or group accounting recalculates the lease. The interface to the lease module has to be agreed with COMP.

### Orders and budgets

- **Orders stay in the P2P system.** An Oracle support answer quoted in the user forum calls the usual load of external orders unsupported ([Oracle community](https://community.oracle.com/mosc/discussion/4501371/peoplesoft-purchasing-loading-purchase-orders-from-third-party)). The voucher carries the order number as information.
- **One system checks the budget.** PSFT offers Commitment Control for the same purpose ([Oracle](https://docs.oracle.com/en/applications/peoplesoft/financials-and-supply-chain-management/9.2.056/peoplesoft-commitment-control/commitment-accounting.html)). Both must not reserve the same amount. COMP decided that only the P2P system reserves. PSFT receives results.

### Errors

```mermaid
stateDiagram-v2
  [*] --> QUEUED: written with the posting
  QUEUED --> SENT: loaded into staging
  SENT --> CONFIRMED: voucher number returned
  SENT --> FAILED: PSFT reports an error
  FAILED --> QUEUED: corrected and sent again
```

| State | Meaning | Who moves on |
| --- | --- | --- |
| QUEUED | Stored together with the posting, not sent yet | Worker |
| SENT | Loaded into staging, no answer yet | PSFT |
| CONFIRMED | PSFT returned a voucher number. It is stored in `psft_voucher` | Nobody, final |
| FAILED | PSFT returned an error. Its text is stored with the message | Accountant |

After an error the process waits at the step **Correct in PSFT and send again**. An accountant who took no part in the purchase corrects the cause in PSFT, for example a missing payment address, writes down what was done and sends again. The message keeps its key and content, so PSFT can never create two vouchers. Test case S36 shows this.

Only the cause in PSFT can be corrected this way. If the posted data itself is wrong, there is no way back yet: a posted invoice is frozen, and a reversal does not exist in the prototype.

### Daily comparison

Once a day the system compares all posted invoices with all vouchers PSFT shows for this source. It also takes over what has been paid. Three findings are possible:

| Finding | When |
| --- | --- |
| Voucher missing in PSFT | Posted here for more than a day or already confirmed, but PSFT shows no voucher |
| Voucher without invoice | PSFT shows a voucher this system does not know |
| Voucher differs from invoice | Number, supplier, amount or currency are not the same |

The payment status is OPEN until PSFT reports the payment date, then PAID. Card purchases have the status NONE.

## Card and rates

Both are specified in outline only. The prototype uses invented data for them.

| File | Content per row | Use | Open |
| --- | --- | --- | --- |
| Card transactions | Card reference without the full number, cardholder, date, merchant, amount, currency, amount in the billing currency, provider's key | Compared with the approved card purchase. A payment without a purchase becomes a finding | Provider and format |
| Currency rates | From, to, date, rate, rate type | Converts approval limits, budgets and postings into the entity's currency and EUR | Which PSFT rate type counts |

## KYRIBA

One message per invoice, once PSFT has confirmed the voucher: ENT, due date, amount, currency, method and mandate. It improves the cash forecast. It is never an order to pay.

**To be decided with treasury:** does PSFT already send open vouchers to KYRIBA? Then only orders and contract instalments should come from here. Otherwise the same payment appears twice. The prototype sends invoices.

## HRTB

- The nightly import brings people, managers and departments. The route is calculated when the requisition is submitted and is then fixed for that requisition.
- Target, not in the prototype: if an approver leaves or moves, open steps go to the new manager and the change is logged.
- HRTB also delivers a **pseudonym** per person for the event log, for example `HR-7F3K2Q`. HRTB alone creates it. It is not random. COMP decided this on 26 December 2026, and the project owner is responsible for it. It never changes and is never given to another person. The import refuses a missing, changed or doubly used pseudonym, and the database blocks a later change.
- Target, not in the prototype: the import stops and raises a finding if a manager chain has a loop or ends early, or if more than 5 % of people changed. The 5 % is a proposal.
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
4. If the invoice names a VAT ID of the buyer, it must belong to the ENT that ordered. Otherwise the ENT could not deduct the tax. An invoice without this ID passes. EU rules ask for it when the buyer owes the tax, for example under reverse charge ([VAT Directive, article 226](https://eur-lex.europa.eu/eli/dir/2006/112/oj/eng)). This check is still missing.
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

Limits: 5 MB and 20 pages per file, and two minutes of text recognition. Pages not reached by then are typed. Data inside a PDF may unpack to 5 MB at most. The choice of Tesseract and the measured results are in the [Framework evaluation](02-framework-evaluation.md#text-recognition).

Oracle offers its own French e-invoicing functions in PeopleSoft ([Oracle blog](https://blogs.oracle.com/peoplesoft/managing-france-e-invoicing-in-peoplesoft)). Decide on one entry point. The recommendation is that the platform delivers to the P2P system, because the check against order and receipt happens here. PSFT then only receives checked vouchers.
