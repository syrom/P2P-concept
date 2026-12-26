# Framework evaluation

## Result

COMP chose **Python, PostgreSQL and Flowable** on 26 December 2026 from three finalists.

## What decides

The requirement is unusual in three ways. Approvers are only known at run time. Auditors must be able to read the process. And PSFT remains the ledger, so a second full ERP brings overlap.

## Long list

| Option | Idea | Outcome |
| --- | --- | --- |
| Python + PostgreSQL + Flowable | Own service, open process engine | Finalist |
| Python + PostgreSQL + Temporal | Own service, processes written as code | Finalist |
| ERPNext, extended | Open ERP with buying functions | Finalist |
| Camunda 8 | Process platform | Out: production use needs a paid Enterprise licence ([Camunda](https://docs.camunda.io/docs/reference/licenses/)) |
| Operaton | Open successor of Camunda 7 | Reserve. Active releases ([Operaton](https://operaton.org/2026/12/18/operaton-2-2-3-and-2-3-0-m1-released/)). Runs BPMN, so it is the exit route from Flowable |
| Odoo Community | Open ERP | Out: full accounting is only in the paid edition ([Odoo](https://www.odoo.com/blog/business-hacks-1/odoo-community-vs-odoo-enterprise-which-one-should-you-choose-for-your-business-2406)) |
| PeopleSoft eProcurement | Oracle's own module in the existing ERP | The option to beat, see below |
| Hyperledger Fabric or another shared chain | Shared ledger with partners | Out as a base. See [AI and event log](08-ai-and-event-log.md) |
| BetterSpend, HexProcure and similar small projects | Ready open-source P2P | Out: too small a community for a system of record |

## The three finalists

### 1. Python + PostgreSQL + Flowable

**How it works.** One Python service holds the business rules. Flowable runs the flows as BPMN diagrams and the rule tables as DMN. PostgreSQL holds all data.

- **For:** the diagram that audit reads is the file that runs. Flowable uses the Apache 2.0 licence ([Flowable](https://www.flowable.com/open-source/docs/oss-introduction)). The approver list is passed in per requisition, which we tested on Flowable 8.0.0.
- **Against:** since version 7 the free edition has no user interface, no admin application and no form engine ([Flowable release notes](https://github.com/flowable/flowable-engine/releases/tag/flowable-7.0.0)). We build work lists and monitoring ourselves. It also adds one Java service to a Python stack.

### 2. Python + PostgreSQL + Temporal

**How it works.** The flow is ordinary Python code. Temporal makes sure it continues after a crash, even if it waits for months.

- **For:** one programming language, excellent recovery and tests, MIT licence ([Temporal](https://github.com/temporalio/temporal)).
- **Against:** the process is code. Audit cannot read it without help, and diagrams must be kept in step by hand. Changing long-running flows needs careful versioning.

### 3. ERPNext, extended

**How it works.** ERPNext already has requests, supplier quotations, orders, receipts and invoices ([ERPNext manual](https://docs.frappe.io/erpnext/user/manual/en/buying)). COMP would extend it and connect it to PSFT.

- **For:** fastest first version, many standard screens.
- **Against:** it brings its own ledger, suppliers and accounts next to PSFT. Changes to core behaviour make upgrades harder. The licence is GPL-3.0 ([ERPNext](https://github.com/frappe/erpnext)). We found no official figure on installations of COMP's size, so a load test would be needed.

## Comparison

Scores from 1 (weak) to 5 (strong). The weights and scores are our judgement, not measurements.

| Criterion | Weight | Flowable | Temporal | ERPNext |
| --- | --- | --- | --- | --- |
| Audit can read and verify the process | 25 % | 5 | 2 | 3 |
| Flexible approval at run time | 15 % | 5 | 5 | 3 |
| Fits next to PSFT without a second ledger | 15 % | 5 | 5 | 2 |
| Tax, accounts and coding per ENT | 10 % | 4 | 4 | 3 |
| Time to a first productive version | 10 % | 3 | 3 | 5 |
| Operation with in-house skills | 10 % | 3 | 4 | 3 |
| Licence and independence | 10 % | 4 | 5 | 3 |
| Room for AI and new functions | 5 % | 5 | 5 | 3 |
| **Weighted result** | 100 % | **4.40** | **3.85** | **3.05** |

The result depends mainly on the first criterion. Temporal draws level if readability for audit weighs only about 8 % instead of 25 %.

## Compared with PeopleSoft eProcurement

COMP already runs PSFT, and Oracle has committed to PeopleSoft support through at least 2037 ([Oracle](https://www.oracle.com/europe/support/premier/software/peoplesoft/)). Its eProcurement module covers requisitions, approvals and catalogues ([Oracle](https://docs.oracle.com/en/applications/peoplesoft/financials-and-supply-chain-management/9.2.057/peoplesoft-eprocurement/peoplesoft-eprocurement.pdf)).

The own system is justified if COMP values run-time project approval across ENTs, independent evidence and AI support. Check the module's licence status and price before the pilot decision. This is the cheapest way to avoid an unnecessary build.

## Not evaluated

| Part | What was chosen | What was not compared |
| --- | --- | --- |
| Database | PostgreSQL, part of all finalists | Other databases, for example the one PSFT already runs on at COMP. If COMP has a standard database team, this deserves a short check |
| Web pages | Plain JavaScript without a framework, enough for the prototype | A framework and a component library for production, with accessibility |
| Reading pages with a language or vision model | Tesseract with fixed rules | A model on the same samples. It belongs to the test with real invoices ([issue 29](https://github.com/syrom/P2P-concept/issues/29)) |

## Text recognition

Invoices without embedded data must be read from the page. **Choice: Tesseract, called through pytesseract.** It runs inside the P2P system, so no invoice leaves COMP. A PDF that contains its own text needs no recognition at all.

| | Tesseract | RapidOCR | PaddleOCR | docTR |
| --- | --- | --- | --- | --- |
| Licence | Apache 2.0 ([Tesseract](https://github.com/tesseract-ocr/tesseract)) | Apache 2.0 ([RapidOCR](https://github.com/RapidAI/RapidOCR)) | Apache 2.0 ([PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)) | Apache 2.0 ([docTR](https://github.com/mindee/doctr)) |
| Words found, document pages | 88.2 % | 90.2 % | 91.6 % | 92.0 % |
| Words found, receipt photos | 37.6 % | 89.4 % | 94.8 % | 95.5 % |
| Time for 190 pictures | 54 s | 137 s | 1,528 s | 865 s |
| Our invoices: clean, scan, photo | 44, 44, 31 of 48 | 47, 31, 32 of 48 | Not measured | Not measured |
| Our time per page | 3.7 s, 10.1 s, 4.6 s | 3.0 s, 3.6 s, 3.2 s | Not measured | Not measured |

Words found and times come from an [independent test with 190 pictures](https://prometheus-maker.github.io/notes/python-ocr-engines-compared.html) with default settings. "Our invoices" are 8 public samples from the [ZUGFeRD corpus](https://github.com/ZUGFeRD/corpus), turned into pictures, then made grainy and crooked (scan) or shaded and distorted (photo). The figures show how many of 48 values (number, date, supplier, net, tax, total) were right. The embedded data of each sample is the reference.

**This was a single measurement during development.** The scripts and the exact list of samples were not kept, so nobody can repeat it as it was. The figures explain the choice, they do not prove a quality level. A repeatable test with real invoices is planned ([issue 29](https://github.com/syrom/P2P-concept/issues/29)). The author of the independent test also runs a paid tool based on two of these programs.

What the test taught us:

- **Preparation matters more than the program.** On one grainy test page Tesseract first found no word at all. After removing the grain and the shadows it found 117. This step is now built in.
- **Tesseract is ahead on scans, the most likely case.** RapidOCR is slightly better on clean pages and equal on photos. No program gave a wrong value that was marked as sure. The field rules were developed with Tesseract and with samples from the same collection, so the comparison may favour it a little.
- **Confidence is not proof.** In a [published test](https://apyhub.com/blog/ocr-in-python-extract-text-from-images-scans-receipts-and-invoices) Tesseract lost the decimal point in four of seven amounts of a clean invoice and still reported high confidence. This is why the system checks all sums, and why an accountant compares every page before an invoice exists.

The samples are mostly German. Before go-live, repeat the test with at least 200 real invoices from Canada and the USA. If photos turn out to be common, RapidOCR can replace Tesseract: only the function `recognise` in `prototype/app/pdfread.py` changes.

## Risks of the choice

| Risk | Answer |
| --- | --- |
| Flowable's free edition slows down or changes | Processes are standard BPMN and DMN. Operaton is the exit route. Business rules sit in Python, not in the engine |
| Own code needs an own team | Small core, automated tests, documentation generated from code. At least two people must know each part |
| Two languages in operation | Flowable runs as a standard container. COMP writes no Java for production, only process files |
