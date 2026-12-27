# Compliance

As of 26 December 2026. This is a working basis for legal, tax and internal audit, not legal advice. Every rule must be confirmed before it goes live.

## The whole in one picture

| Goal | How the system reaches it |
| --- | --- |
| Traceable | One number per purchase connects request, approval, order, receipt, invoice, posting and voucher |
| Unchangeable | Originals under object lock, log entries linked by fingerprints, closed documents frozen with their lines |
| Provable | A seal per hour. A qualified timestamp for each seal will prove from outside that the log existed in this form (not built yet) |
| Separated duties | The system blocks forbidden combinations and logs the attempt |
| Reproducible | Tax rules, limits and process versions carry dates |

## France

| Rule | What it means here | Status |
| --- | --- | --- |
| E-invoicing since 1 September 2026: all receive, large and mid-size companies issue, through an approved platform ([service-public.gouv.fr](https://entreprendre.service-public.gouv.fr/actualites/A18953)) | A contract with an approved platform is needed. There were 159 on 14 December 2026 ([Facture Sereine](https://facturesereine.fr/observatoire-plateformes-agreees/)) | Interface designed, provider open |
| A company that cannot receive risks EUR 500 after notice, then EUR 1,000 every three months ([service-public.gouv.fr](https://entreprendre.service-public.gouv.fr/actualites/A18802)) | Check now for every French ENT | Open |
| The buyer refuses an invoice with the status "Refusée" ([Chorus Pro](https://portail.chorus-pro.gouv.fr/aife_documentation?id=kb_article_view&sysparm_article=KB0012866)) | A refusal creates this message with the reason | In the prototype |
| Payment at most 60 days after the invoice date, or 45 days end of month if agreed ([Code de commerce, version of 1 January 2027](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000054567689/2027-01-01)) | Terms above 60 days create a finding | In the prototype |
| Late payment: fine up to EUR 2 million ([Code de commerce](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000043750778)) | The due date is calculated on receipt. Work lists sort by due date | Partly |
| A reliable audit trail links invoice and delivery ([BOFiP](https://bofip.impots.gouv.fr/bofip/8865-PGP.html/identifiant=BOI-TVA-DECLA-30-20-30-20-20131018)) | The transaction number and the match provide it. It must be described in writing | Basis in these documents |
| Six years of tax retention ([Livre des procédures fiscales](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000041471233/)), ten years for accounting records ([BOFiP](https://bofip.impots.gouv.fr/export/pdf/4868)) | Ten years for invoices, orders and the log | Target |
| Sapin II, article 17: measures against corruption, including accounting controls ([Légifrance](https://www.legifrance.gouv.fr/loda/article_lc/LEGIARTI000051752923)) | Segregation of duties, sourcing with reasons, splitting check, findings | In the prototype. The third-party check is outside this system |
| VAT rules move into a new code by ordinance 2025-1247 ([Légifrance](https://www.legifrance.gouv.fr/loda/id/JORFARTI000053092098)) | References are data and can be updated | Entry into force to be confirmed by tax |

## European Union

| Rule | What it means here | Status |
| --- | --- | --- |
| Mandatory invoice content, article 226 of the VAT Directive ([EUR-Lex](https://eur-lex.europa.eu/eli/dir/2006/112/oj/eng)) | Completeness check on receipt | Partly |
| Digital reporting for trade within the EU from 1 July 2030 ([European Commission](https://taxation-customs.ec.europa.eu/taxation/vat/vat-digital-age-vida_en)) | Structured data per line are already stored | Prepared |
| Germany: receiving since 2025. Suppliers with more than EUR 800,000 turnover must issue e-invoices from **1 January 2027**, all others from 2028 ([Finanzamt Mittelfranken-Ost](https://www.finanzamt-mittelfranken-ost.de/steuerinfos/weitere-themen/e-rechnung)) | German ENTs will receive far more structured invoices within days | Check the current receiving route now |
| Belgium: e-invoicing between companies since 1 January 2026 ([FPS Finance](https://finance.belgium.be/en/enterprises/vat/e-invoicing/mandatory-use-structured-electronic-invoices-2026)) | Peppol access point, if there is a Belgian ENT | Open |
| Germany: ten years for books, eight years for vouchers, readable and machine-analysable ([§ 147 AO](https://www.gesetze-im-internet.de/ao_1977/__147.html)) | Export for tax auditors | Target |
| GDPR ([EUR-Lex](https://eur-lex.europa.eu/legal-content/EN-DE-FR/TXT/?uri=CELEX:32016R0679)) | See data protection below | Target |
| AI Act: transparency since 2 August 2026, high-risk rules from 2 December 2027 ([Bundesnetzagentur](https://www.bundesnetzagentur.de/EN/Areas/Digitalisation/AI/01_Objectives/start.html)) | AI drafts are labelled. The planned uses do not rate employees. Legal confirms the classification | Labelled in the prototype |
| IFRS 16 for leases ([IFRS](https://www.ifrs.org/issued-standards/list-of-standards/ifrs-16-leases/)) | Lease contracts carry a marker and go to group accounting | In the prototype. The calculation is outside |

The other EU countries with an ENT need the same short check. The brief does not name them.

## Canada

| Rule | What it means here | Status |
| --- | --- | --- |
| For input tax credits the required invoice details increase at CAD 100 and CAD 500 ([CRA](https://www.canada.ca/en/revenue-agency/services/forms-publications/publications/news118/news118-excise-gst-hst-news-no-118.html)) | The accountant gets a hint when the GST or QST number is missing on a page without embedded data, and a reminder from CAD 500 | Prototype |
| Records for six years, kept in Canada unless the CRA permits otherwise ([CRA](https://www.canada.ca/en/revenue-agency/services/tax/technical-information/excise-taxes-other-levies/memoranda/x6-1-books-records.html)) | **Decision needed:** ask for permission or keep a copy in Canada | Open |
| GST 5 % and QST 9.975 % in Québec ([Revenu Québec](https://www.revenuquebec.ca/en/businesses/consumption-taxes/gsthst-and-qst/basic-rules-for-applying-the-gsthst-and-qst/)). Other provinces differ ([CRA](https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/gst-hst-businesses/charge-collect-which-rate/calculator.html)) | One tax row per component and line | Québec, Ontario (HST 13 %) and Nova Scotia (HST 14 %, 15 % until 31 March 2025) in the prototype. For goods the delivery address decides ([CRA](https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/gst-hst-businesses/charge-collect-place-supply.html)). Other provinces are added as data |
| Québec: software in French, including in-house software ([OQLF](https://www.oqlf.gouv.qc.ca/francisation/entreprises/outils-logiciels.html)) | The user interface needs French before go-live in Québec | The whole interface is available in French, including messages and process diagrams. Master data and typed texts are not. A Québec employee has to review the wording |

## United States

| Rule | What it means here | Status |
| --- | --- | --- |
| Sales tax by state and place, for example up to 8.25 % in Texas ([Texas Comptroller](https://comptroller.texas.gov/taxes/sales//)) | No input tax. The tax is part of the cost | Texas in the prototype. A rate service is needed for more places |
| Use tax when the supplier charges none ([Texas Comptroller](https://comptroller.texas.gov/taxes/sales/use-tax.php)) | The system calculates it and posts a liability | In the prototype |
| Form 1099-NEC from USD 2,000 for 2026 ([IRS](https://www.irs.gov/businesses/small-businesses-self-employed/am-i-required-to-file-a-form-1099-or-other-information-return)) | The marker sits in the PSFT supplier master. PSFT reports | In PSFT |
| Electronic records need an audit trail from the record to the books, and system documentation ([IRS, Rev. Proc. 98-25](https://www.irs.gov/pub/irs-tege/epche403.pdf)) | Transaction number, data model and process documents | Basis in these documents |
| Records at least until the limitation period ends, often three years ([IRS](https://www.irs.gov/businesses/small-businesses-self-employed/how-long-should-i-keep-records)) | The group rule of ten years covers this | Target |

COMP is listed in France. If it also had securities registered in the USA, further control duties would apply. Please confirm that this is not the case.

## Tax determination with examples

The rule table asks, in this order: where does the supply take place, where is the supplier, is it goods or a service, and what is bought. The result is one or more tax rows per line.

- **Place.** For goods, rent and energy the delivery address of the requisition counts, for other services the seat of the entity. This is a simplification. Services tied to a property or an event can follow other rules, and an accountant has to correct them.
- **Most specific rule wins, as a whole.** A rule for Québec replaces a rule for all of Canada. Rows of both are never mixed.
- **Day.** Each rule has a period of validity. The day that counts is the tax point on the invoice, else the delivery date, else the end of the invoiced period, else the invoice date.
- **No rule, or a place outside the country of the entity.** An accountant decides. Foreign tax cannot be deducted in the own tax return, and a refund procedure is not part of the prototype.

### Comparison with the invoice

The tax on the invoice is compared per rate on the summed amounts. A supplier may also round per line. The accepted difference is a policy value, EUR 0.05 or the same number in the invoice currency at the start. This value is an assumption.

If an accountant accepts another difference, the system deducts the lower of two amounts: the tax by rule and the tax on the invoice. Tax charged above the rule becomes cost. An invoice therefore never leads to a higher deduction than it shows. The rounding account takes at most one cent. A larger gap stops the posting.

### Examples

| Case | Line | Rule | Result | Test |
| --- | --- | --- | --- | --- |
| Two rates on one invoice | Books and office supplies | 5.5 % and 20 % ([Code général des impôts](https://www.legifrance.gouv.fr/codes/section_lc/LEGITEXT000006069577/LEGISCTA000006147022/)) | Two codes, tax of EUR 262.00 | S04 |
| Service from another EU country | Consulting, EUR 18,000 | Reverse charge at 20 % | EUR 3,600 due and deductible. Payable stays EUR 18,000 | S02 |
| Goods from the USA into France | Vibration sensors, USD 6,200 | Import VAT, declared by the buyer ([French customs](https://www.douane.gouv.fr/fiche/tva-limportation-les-essentiels)) | USD 1,240 due and deductible | S23 |
| Campaign in Québec | Service | GST 5 % and QST 9.975 % | CAD 2,770.38 in two components | S12 |
| Card purchase in Texas | Supplier charges no tax | Use tax 8.25 % | USD 59.40 as cost and liability | S08 |
| Annual insurance in France | Insurance | VAT exempt ([BOFiP](https://bofip.impots.gouv.fr/bofip/14279-PGP.html/identifiant=BOI-TVA-CHAMP-30-10-70-20240724)) | No VAT. Twelve monthly expenses | S06 |
| No rule found | Service from a country without a rule | An accountant chooses the code | Logged with a reason | S24 |

Further rates in the demo data: Germany 19 % and 7 % ([Finanzamt Nürnberg](https://www.finanzamt-nuernberg.de/fileadmin/RESSOURCEN/INFORMATIONEN/Steuerinfos/Steuerarten/Umsatzsteuer/Wissenswertes_zur_Umsatzsteuer_Jan_2026.pdf)) with reverse charge under [§ 13b UStG](https://www.gesetze-im-internet.de/ustg_1980/__13b.html), Spain 21 % ([Agencia Tributaria](https://sede.agenciatributaria.gob.es/Sede/iva/calculo-iva-repercutido-clientes/tipos-impositivos-iva.html)) and Singapore 9 % ([IRAS](https://www.iras.gov.sg/taxes/goods-services-tax-(gst)/charging-gst-(output-tax)/when-to-charge-goods-and-services-tax-(gst)/prevailing-rate-of-9)).

## Retention

| Data | Proposed period | Afterwards |
| --- | --- | --- |
| Invoices, orders, contracts, postings, event log | 10 years after the end of the year. Contracts: 10 years after they end | Delete with a record of the deletion |
| Rejected requisitions, losing offers | 3 years, to be confirmed | Delete |
| AI inputs | 1 year, to be confirmed | Delete text, keep the decision |
| Asset invoices in the USA | Until the limitation period after disposal | Delete |

**Deletion and an unchangeable log.** The log never contains names, personnel numbers or typed texts:

| What | In the log | Elsewhere | After the retention period |
| --- | --- | --- | --- |
| Person | Pseudonym from HRTB, for example `HR-7F3K2Q` | Table `person` connects it with the name. The screens show names only. Database users of the application cannot list pseudonyms, only ask for the name behind one they have met | HRTB and this system delete the connection. How far the entry can then still be traced depends on how HRTB forms the pseudonym |
| Comment, reason, note, conclusion | A fingerprint, mixed with a random value | Table `event_text` | The daily supervision run deletes the text and the random value, and logs how many |
| Amounts, documents, steps | In clear text | | Stay with the log |

The chain stays valid after a deletion, because it only covers the fingerprints. The check also notices when somebody changes a typed text or deletes it too early. The period is a rule in the table `policy`, with ten years as the start value. COMP confirmed ten years for the prototype on 26 December 2026. Local periods may follow later.

**Limits.** As long as the connection exists, pseudonymised data are still personal data ([EDPB guidelines 01/2025](https://www.edpb.europa.eu/system/files/2025-01/edpb_guidelines_202501_pseudonymisation_en.pdf), [CNIL](https://www.cnil.fr/fr/identifier-les-donnees-personnelles)). The rules on access, information and deletion therefore still apply. The pseudonym is not random, by decision of COMP of 26 December 2026. The project owner is responsible for this choice. Requisitions, approvals and findings themselves keep names and texts and need their own deletion run, which does not exist yet ([issue 26](https://github.com/syrom/P2P-concept/issues/26)). The prototype does not delete the connection between pseudonym and name.

## Data protection

- Purpose: purchasing and evidence only, no performance rating of employees.
- A data protection impact assessment before the pilot, because all 15,000 employees are recorded.
- Works councils early. In Germany they have a say in technical systems suited to monitoring employees ([§ 87 BetrVG](https://www.gesetze-im-internet.de/betrvg/__87.html)).
- If AI runs in the cloud: EU region, no training with COMP data, contract on data processing. Own GPUs avoid the transfer.
