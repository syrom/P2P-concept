# Compliance

As of 27 December 2026. This is a working basis for legal, tax and internal audit, not legal advice. Every rule must be confirmed before it goes live.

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
| E-invoicing since 1 September 2026: all receive, large and mid-size companies issue, through an approved platform ([service-public.gouv.fr](https://entreprendre.service-public.gouv.fr/actualites/A18953)) | A contract with an approved platform is needed. COMP chose GENERIX. The official list shows it as registered on 11 December 2025, with the audit report still to come ([list of the tax administration](https://www.impots.gouv.fr/sites/default/files/media/1_metier/2_professionnel/EV/2_gestion/290_facturation_electronique/listes_plateformes_agreees/liste_pa_attente_rapport_audit.ods), read on 27 December 2026) | Provider chosen, interface open |
| A company that cannot receive risks EUR 500 after notice, then EUR 1,000 every three months ([service-public.gouv.fr](https://entreprendre.service-public.gouv.fr/actualites/A18802)) | Check now for every French ENT | Open |
| The buyer refuses an invoice with the status "Refusée" ([Chorus Pro](https://portail.chorus-pro.gouv.fr/aife_documentation?id=kb_article_view&sysparm_article=KB0012866)) | A refusal creates this message with the reason | In the prototype |
| Payment at most 60 days after the invoice date, or 45 days end of month if agreed ([Code de commerce, version of 1 January 2027](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000054567689/2027-01-01)) | Terms above 60 days create a finding | In the prototype |
| Late payment: fine up to EUR 2 million ([Code de commerce](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000043750778)) | The due date is the invoice date plus the agreed days. Work lists sort by due date. The variant "45 days end of month" cannot be calculated yet | Partly |
| A reliable audit trail links invoice and delivery ([BOFiP](https://bofip.impots.gouv.fr/bofip/8865-PGP.html/identifiant=BOI-TVA-DECLA-30-20-30-20-20131018)) | The transaction number and the match provide it. It must be described in writing | Basis in these documents |
| Six years of tax retention ([Livre des procédures fiscales](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000041471233/)), ten years for accounting records ([BOFiP](https://bofip.impots.gouv.fr/export/pdf/4868)) | Ten years for invoices, orders and the log | Target |
| Sapin II, article 17: measures against corruption, including accounting controls ([Légifrance](https://www.legifrance.gouv.fr/loda/article_lc/LEGIARTI000051752923)) | Segregation of duties, sourcing with reasons, splitting check, findings | In the prototype. The third-party check is outside this system |
| Input VAT is deductible when the tax becomes due at the supplier. For services this is the payment, unless the supplier opted for debits ([CGI, article 269](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000044983827), [BOFiP on deduction](https://bofip.impots.gouv.fr/bofip/1133-PGP.html/identifiant=BOI-TVA-DED-40-20-20250108), [BOFiP on debits](https://bofip.impots.gouv.fr/export/pdf/2153)) | The posting must hold the VAT on services back until payment, or read the option for debits from the invoice | **Not built.** The prototype deducts at posting for goods and services |
| VAT rules move into a new code, the CIBS. First planned for 1 September 2026, now **1 January 2027**. References to the old code stay possible until 30 June 2028 ([BOFiP, ordinance 2026-671](https://bofip.impots.gouv.fr/bofip/15140-PGP.html/ACTU-2026-00126)) | Legal references in tax rules are data. They have to be replaced with the official concordance table | To do before 30 June 2028 |

## European Union

| Rule | What it means here | Status |
| --- | --- | --- |
| Mandatory invoice content, article 226 of the VAT Directive ([EUR-Lex](https://eur-lex.europa.eu/eli/dir/2006/112/oj/eng)) | Completeness check on receipt | Partly |
| Digital reporting for trade within the EU from 1 July 2030 ([European Commission](https://taxation-customs.ec.europa.eu/taxation/vat/vat-digital-age-vida_en)) | Structured data per line are already stored | Prepared |
| Germany: receiving since 2025. Suppliers with more than EUR 800,000 turnover must issue e-invoices from **1 January 2027**, all others from 2028 ([Federal Ministry of Finance](https://www.bundesfinanzministerium.de/Content/DE/FAQ/e-rechnung.html)) | German ENTs will receive far more structured invoices within days | Check the current receiving route now |
| Belgium: e-invoicing between companies since 1 January 2026 ([FPS Finance](https://finance.belgium.be/en/enterprises/vat/e-invoicing/mandatory-use-structured-electronic-invoices-2026)) | Peppol access point, if there is a Belgian ENT | Open |
| Germany: ten years for books, eight years for vouchers, readable and machine-analysable ([§ 147 AO](https://www.gesetze-im-internet.de/ao_1977/__147.html)) | Export for tax auditors | Target |
| GDPR ([EUR-Lex](https://eur-lex.europa.eu/legal-content/EN-DE-FR/TXT/?uri=CELEX:32016R0679)) | See data protection below | Target |
| AI Act: transparency since 2 August 2026, high-risk rules from 2 December 2027 ([Bundesnetzagentur](https://www.bundesnetzagentur.de/EN/Areas/Digitalisation/AI/01_Objectives/start.html)) | AI drafts are labelled. The planned uses do not rate employees. Legal confirms the classification | Labelled in the prototype |
| IFRS 16 for leases ([IFRS](https://www.ifrs.org/issued-standards/list-of-standards/ifrs-16-leases/)) | Lease contracts carry a marker and go to group accounting | In the prototype. The calculation is outside |

The other EU countries with an ENT are in the table [Other countries](#other-countries-of-the-group).

## Canada

| Rule | What it means here | Status |
| --- | --- | --- |
| For input tax credits the required invoice details increase at CAD 100 and CAD 500 ([CRA](https://www.canada.ca/en/revenue-agency/services/forms-publications/publications/news118/news118-excise-gst-hst-news-no-118.html)) | The accountant gets a hint when the GST or QST number is missing on a page without embedded data, and a reminder from CAD 500 | Prototype |
| Records for six years, kept in Canada unless the CRA permits otherwise. Access from Canada to a server abroad is not enough ([CRA](https://www.canada.ca/en/revenue-agency/services/forms-publications/publications/15-1/general-requirements-books-records.html)) | COMP decided to keep a copy in Canada | Open, [issue 20](https://github.com/syrom/P2P-concept/issues/20) |
| GST 5 % and QST 9.975 % in Québec ([Revenu Québec](https://www.revenuquebec.ca/en/businesses/consumption-taxes/gsthst-and-qst/basic-rules-for-applying-the-gsthst-and-qst/)). Other provinces differ ([CRA](https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/gst-hst-businesses/charge-collect-which-rate/calculator.html)) | One tax row per component and line | Québec, Ontario (HST 13 %) and Nova Scotia (HST 14 %, 15 % until 31 March 2025) in the prototype. For goods the delivery address decides ([CRA](https://www.canada.ca/en/revenue-agency/services/tax/businesses/topics/gst-hst-businesses/charge-collect-place-supply.html)). Other provinces are added as data |
| Québec: privacy impact assessment before a project for a system with personal information, and before such information leaves Québec. A person must be told of a decision made only by a machine ([Act P-39.1, sections 3.3, 12.1 and 17](https://www.legisquebec.gouv.qc.ca/en/document/cs/P-39.1)) | One assessment for the system and one for storage in Europe. Approvals and refusals are always made by people | To do before the pilot in Québec |
| Québec: software in French, including in-house software ([OQLF](https://www.oqlf.gouv.qc.ca/francisation/entreprises/outils-logiciels.html)) | The user interface needs French before go-live in Québec | The whole interface is available in French, including messages and process diagrams. Master data and typed texts are not. A Québec employee has to review the wording |

## United States

| Rule | What it means here | Status |
| --- | --- | --- |
| Sales tax by state and place, for example up to 8.25 % in Texas ([Texas Comptroller](https://comptroller.texas.gov/taxes/sales//)) | No input tax. The tax is part of the cost | Texas in the prototype, with the highest rate as one rate for the whole state. A rate service is needed for more places |
| Use tax when the supplier charges none ([Texas Comptroller](https://comptroller.texas.gov/taxes/sales/use-tax.php)) | The system calculates it and posts a liability | In the prototype |
| Form 1099-NEC from USD 2,000 for 2026 ([IRS](https://www.irs.gov/businesses/small-businesses-self-employed/am-i-required-to-file-a-form-1099-or-other-information-return)) | The marker sits in the PSFT supplier master. PSFT reports | In PSFT |
| Electronic records need an audit trail from the record to the books, and system documentation ([IRS, Rev. Proc. 98-25](https://www.irs.gov/pub/irs-tege/epche403.pdf)) | Transaction number, data model and process documents | Basis in these documents |
| Records at least until the limitation period ends, often three years ([IRS](https://www.irs.gov/businesses/small-businesses-self-employed/how-long-should-i-keep-records)) | The group rule of ten years covers this | Target |

COMP is listed in France. If it also had securities registered in the USA, further control duties would apply. COMP has none (decision 12 in the [roadmap](10-roadmap.md#decisions-by-comp)).

## Other countries of the group

A first check for the countries of decision 5 that have no section above. Only the standard rate and the duty to send electronic invoices between companies in the country were checked, in official sources. The prototype has a few rules for Spain and Singapore and none for the others. An accountant decides there. The full rules follow with the list of entities ([issue 11](https://github.com/syrom/P2P-concept/issues/11)).

| Country | Standard rate | E-invoices between companies |
| --- | --- | --- |
| GBR | 20 % ([GOV.UK](https://www.gov.uk/vat-rates)) | Planned from 1 April 2029 ([HMRC roadmap](https://www.gov.uk/government/publications/e-invoicing-implementation-roadmap/roadmap-for-e-invoicing-implementation)) |
| SWE | 25 % ([Skatteverket](https://www.skatteverket.se/servicelankar/otherlanguages/inenglish/businessesandemployers/startingandrunningaswedishbusiness/declaringtaxesbusinesses/vat/vatratesongoodsandservices.4.676f4884175c97df419255d.html)) | No duty, under investigation ([European Commission](https://ec.europa.eu/digital-building-blocks/sites/spaces/einvoicingCFS/pages/956171307/2026+Sweden+2026+eInvoicing+Country+Sheet)) |
| ROU | 21 % since 1 August 2025 ([ANAF](https://static.anaf.ro/static/10/Anaf/AsistentaContribuabili_r/Cotele_de_TVA_09.2025.pdf)) | Mandatory since 1 July 2024 ([ANAF](https://static.anaf.ro/static/10/Brasov/Brasov/facturarea_electronica.pdf)) |
| BGR | 20 % ([Ministry of Finance](https://www.minfin.bg/en/790)) | No duty in the sheet for 2025 ([European Commission](https://ec.europa.eu/digital-building-blocks/sites/spaces/einvoicingCFS/pages/881983567/2025+Bulgaria+2025+eInvoicing+Country+Sheet)) |
| ESP | 21 % ([Agencia Tributaria](https://sede.agenciatributaria.gob.es/Sede/ayuda/manuales-videos-folletos/manuales-practicos/manual-iva-2026/capitulo-03-hecho-imponible-exenciones/tipo-impositivo.html)) | Mandatory from 6 October 2027 above EUR 8 million turnover, for all others from 6 October 2028 ([Agencia Tributaria](https://sede.agenciatributaria.gob.es/Sede/iva/novedades-iva/novedades-normativa-2026/orden-hac-1028-2026-2-electronica.html)) |
| ITA | 22 % ([Agenzia delle Entrate](https://www.agenziaentrate.gov.it/portale/web/english/general-vat-rules-and-rates)) | Mandatory since 1 January 2019 ([Agenzia delle Entrate](https://www.agenziaentrate.gov.it/portale/it/aree-tematiche/fatturazione-elettronica/guida-fatturazione-elettronica/la-fattura-elettronica)) |
| POL | 23 % ([Ministry of Finance](https://podatki.gov.pl/en/value-added-tax/general-vat-rules-and-rates)) | Mandatory through KSeF since 1 February 2026 for large and 1 April 2026 for other companies ([Ministry of Finance](https://www.gov.pl/web/finanse/co-warto-wiedziec-przed-startem-ii-etapu-wdrozenia-krajowego-systemu-e-faktur)) |
| UKR | 20 % ([State Tax Service](https://tax.gov.ua/data/files/715669.pdf)) | Tax invoices are electronic and registered with the state ([Tax Code, article 201](https://zakon.rada.gov.ua/laws/show/2755-17)) |
| JPN | 10 % ([National Tax Agency](https://www.nta.go.jp/english/taxes/consumption_tax/pdf/2026/general_02.pdf)) | No duty ([Digital Agency](https://www.digital.go.jp/en/policies/electronic_invoice_faq_01)) |
| AUS | 10 % ([ATO](https://www.ato.gov.au/businesses-and-organisations/gst-excise-and-indirect-taxes/gst/how-gst-works)) | No official statement found, to be checked |
| CHN | 13 %, also 9 % and 6 % ([State Taxation Administration](https://fgk.chinatax.gov.cn/eng/c102962/c102968/c102969/c5245967/content.html)) | State e-invoice in use nationwide since 1 December 2024 ([State Taxation Administration](https://www.chinatax.gov.cn/chinatax/n810356/n3010387/c5236173/content.html)). Whether it is a duty has to be checked |
| MAR | 20 % ([Code général des impôts 2026](https://www.finances.gov.ma/Publication/dgi/2025/cgi-2026-fr.pdf)) | No start date found, to be checked |
| VNM | 10 %. For many goods and services 8 % until 31 December 2026 ([Resolution 204/2025](https://xaydungchinhsach.chinhphu.vn/toan-van-nghi-quyet-so-204-2025-qh15-ve-giam-thue-gia-tri-gia-tang-119250628082120511.htm)) | Electronic invoices since 1 July 2022 ([Ministry of Finance](https://www.mof.gov.vn/chuyen-doi-so/bo-tai-chinh-chuyen-doi-so/hoan-thien-hanh-lang-phap-ly-hoa-don-dien-tu)) |
| SGP | 9 % ([IRAS](https://www.iras.gov.sg/taxes/goods-services-tax-(gst)/basics-of-gst/current-gst-rates)) | Invoice data go to the tax authority, for existing companies in steps from 1 April 2028 to 1 April 2031 ([IRAS](https://www.iras.gov.sg/taxes/goods-services-tax-(gst)/gst-invoicenow-requirement)) |
| IND | 18 % ([Government of India](https://pib.gov.in/PressReleasePage.aspx?PRID=2163555)) | Mandatory from INR 50 million turnover since 1 August 2023 ([Government of India](https://pib.gov.in/PressReleseDetail.aspx?PRID=1990977&reg=3&lang=1)) |
| BRA | Several taxes in parallel. 2026 is a test year for the new CBS (0.9 %) and IBS (0.1 %) ([Ministry of Finance](https://www.gov.br/fazenda/pt-br/acesso-a-informacao/acoes-e-programas/reforma-tributaria/perguntas-e-respostas)) | Electronic tax documents must show CBS and IBS since 1 January 2026 ([Receita Federal](https://www.gov.br/receitafederal/pt-br/assuntos/noticias/2025/dezembro/comunicado-conjunto)) |

**What follows for the project:** in Italy, Romania, Poland and India, and soon in Spain, invoices reach the buyer through a state system or a fixed format. These entities need a connection of their own before they start. An email with a PDF is not enough there.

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

Further rates in the demo data: Germany 19 % and 7 % ([§ 12 UStG](https://www.gesetze-im-internet.de/ustg_1980/__12.html)) with reverse charge under [§ 13b UStG](https://www.gesetze-im-internet.de/ustg_1980/__13b.html), Spain 21 % ([Agencia Tributaria](https://sede.agenciatributaria.gob.es/Sede/iva/calculo-iva-repercutido-clientes/tipos-impositivos-iva.html)) and Singapore 9 % ([IRAS](https://www.iras.gov.sg/taxes/goods-services-tax-(gst)/charging-gst-(output-tax)/when-to-charge-goods-and-services-tax-(gst)/prevailing-rate-of-9)).

## Retention

| Data | Proposed period | Afterwards |
| --- | --- | --- |
| Invoices, orders, contracts, postings, event log | 10 years after the end of the year. Contracts: 10 years after they end | Delete with a record of the deletion |
| Rejected requisitions, losing offers | 3 years, to be confirmed | Delete |
| AI inputs | 1 year, to be confirmed | Delete text, keep the decision |
| Asset invoices in the USA | Until the limitation period after disposal | Delete |

The group rule of ten years covers the periods we could confirm so far:

| Country | Invoices and vouchers | Special point |
| --- | --- | --- |
| France | Ten years for accounting documents ([Code de commerce, L123-22](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000006219327)) | Six years for tax purposes |
| Germany | Eight years, books ten years ([§ 147 AO](https://www.gesetze-im-internet.de/ao_1977/__147.html)) | Machine-analysable |
| United Kingdom | At least six years for VAT ([GOV.UK](https://www.gov.uk/charge-reclaim-record-vat/keeping-vat-records)) | |
| Canada | Six years after the end of the year ([CRA](https://www.canada.ca/en/revenue-agency/services/forms-publications/publications/15-1/general-requirements-books-records.html)) | Stored in Canada |
| Québec | Personal information is destroyed or anonymised when its purpose is achieved, unless a law sets a period ([Act P-39.1, section 23](https://www.legisquebec.gouv.qc.ca/en/document/cs/P-39.1)) | Ten years need a reason there, because the tax period is shorter |
| USA | Until the limitation period ends, often three years ([IRS](https://www.irs.gov/businesses/small-businesses-self-employed/how-long-should-i-keep-records)) | Longer for assets |
| All others | Not checked yet ([issue 26](https://github.com/syrom/P2P-concept/issues/26)) | |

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
- Employee representatives early, before the decision to introduce the system:

| Country | Rule |
| --- | --- |
| Germany | The works council has a say in technical systems suited to monitoring employees ([§ 87 BetrVG](https://www.gesetze-im-internet.de/betrvg/__87.html)) |
| France | The CSE is consulted on new technologies ([Code du travail, L2312-8](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000043975196)). It is informed and consulted before the decision on means that allow monitoring of employees ([L2312-38](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000035610275/)) |
| Québec | No consultation of this kind was checked. The privacy impact assessment applies, see [Canada](#canada) |
| Other countries | Not checked yet |

- If AI runs in the cloud: EU region, no training with COMP data, contract on data processing. Own GPUs avoid the transfer.
