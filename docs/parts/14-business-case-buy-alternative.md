# Business case: buying from a SaaS provider

Version 1.0, 30 December 2026. Compares both variants of own software in the [business case](13-business-case.md) with buying the same service from Ivalua, Zycus, Zip or Basware. Same load, same period, same rules. All amounts without VAT, in prices of December 2026.

## Result

In brackets: all inputs at their low and at their high value.

{{result}}

- **Ivalua costs EUR {{ivalua_gap}} million more** than own software in the cloud, {{ivalua_gap_percent}} % more. It is the most complete suite of the four, and its price rests on a signed contract. No single change below makes it cheaper than own software.
- **Zip, Basware and Zycus cost about as much as own software in the cloud**: {{zip_gap}}, {{basware_gap}} and {{zycus_gap}} million. This is within the uncertainty of the estimates. Money does not decide between them.
- **Own software on premises is dearer** than Zip, Basware and Zycus, and cheaper than Ivalua.
- **The money goes elsewhere.** With a provider, COMP needs about {{posts_saved}} posts fewer and saves most of the development, but pays a fee. The interfaces, the tax rules and the rollout to 35 ENTs remain in both cases.

**How sure is this?** The four prices do not have the same quality:

| Provider | Basis of the price | Quality |
| --- | --- | --- |
| Basware | Official price list for the UK public sector, January 2026, by number of invoices | High for the fee. Implementation is a judgement |
| Ivalua | Signed contracts of US states, unlimited users | High for the fee, but US public sector. A private buyer may get other terms |
| Zycus | Market estimate of one consultant | Low |
| Zip | Market estimates by the same consultant | Very low, the source contradicts itself (see [fees](#subscription-fees)). For Zip the fewest functions are documented |

## Recommendation

**Own software in the cloud remains the plan, and COMP gets binding offers before the build starts.** The costs alone do not justify own software: they are about equal. The reasons are the approval by PROJ_CODE, the complete evidence in COMP's hands and independence from a provider. Against it stands the risk of the build.

| Alternative | For | Against |
| --- | --- | --- |
| A. Build now | No delay | Decision without a single binding price from a provider |
| **B. Tender first, then decide (recommended)** | Real prices before the large spend, answers on PSFT and evidence | About three months, {{b_select}} days of work |
| C. Buy now | No build risk, fewer specialists to find | Prices of Zycus and Zip are estimates, fit with COMP's rules is not proven |

### Steps for alternative B

| Step | What | Why |
| --- | --- | --- |
| 1 | Tender with Basware, Zycus and Zip, about three months. Ivalua only if it accepts the price limit below | About {{b_select}} days of work, EUR {{select_k}} thousand. Small against EUR {{reserve_software_k}} thousand for the software |
| 2 | Decide with the price limits below and the ten questions at the end | Offers replace estimates |
| 3 | Only then start step 1 of the [roadmap](10-roadmap.md) | Money spent on own software is lost if COMP changes to a provider later. Only the tax rules, the test cases and part of the interfaces can be used again |

**Fall back on a provider if one of these is true:**

- COMP cannot hire or keep the three developers and the platform engineers. This is the strongest reason, because own software depends on few people.
- A binding offer is below the price limit and the provider passes the questions on evidence, PSFT and approval by PROJ_CODE.
- The build needs clearly more days than planned. From {{basware_software_percent}} % more days Basware is cheaper, from {{zycus_software_percent}} % more Zycus.

**Stay with own software if** no provider passes these questions, or if the offers differ by less than about 10 % from own software and the team can be hired.

### Price limits

At this yearly fee, buying costs the same as own software in the cloud over the build and five years.

{{break_even}}

The last column shows the same limit from the other side: how many more days the software may take before the provider is cheaper. A minus means that the provider is already cheaper in the base case.

## Where the money goes

{{blocks}}

## Subscription fees

Per year, for 15,000 potential users and 250,000 invoices.

{{fees}}

**Ivalua.** The State of North Dakota signed in 2024 for unlimited users. The contract fixes the prices for purchasing (USD 450,000), invoicing (300,000), invoice reading (50,000) and encryption (30,000), together USD 830,000 per year ([contract](https://s3.us-west-2.amazonaws.com/naspovaluepoint/1716922693_Ivalua%20PA%20&%20Exhibits%20-%20Executed.pdf)). The state has about 9,600 posts, 16,200 with its universities ([state budget](https://ndlegis.gov/sites/default/files/fiscal/2025-27/docs/sba-supplement-2026.pdf)), so its size is close to COMP. These are prices for additions to an existing order. Sourcing was in that order without a price of its own, so the base case adds a market value for it.

**Basware.** The price list goes by invoices, not by users. 250,000 invoices cost GBP 253,999 for invoices ([price list](https://assets.applytosupply.digitalmarketplace.service.gov.uk/g-cloud-15/documents/92336/657305259918083-pricing-document-2026-01-22-0936.pdf)) and GBP 121,932 for purchasing ([price list](https://assets.applytosupply.digitalmarketplace.service.gov.uk/g-cloud-15/documents/92336/454044914140617-pricing-document-2026-01-22-0935.pdf)). Basware was not in the question. It is added because it is the only one with a public price and it is an approved platform in France.

**Zycus and Zip** publish no prices. The estimates come from one consultant.

For Zip they contradict each other. The [same page](https://vendorbenchmark.com/blog/intake-to-procure-platform-pricing-benchmark) gives:

| Basis | For COMP, USD per year |
| --- | ---: |
| Flat fee of the largest size, 220,000 to 400,000 | 400,000, used as base |
| USD 45 to 85 per user and year, 15,000 users | 675,000 to 1,275,000, the upper end used as high value |
| USD 28 per active requester and month, 10,200 requesters | 3,427,200, not used |

Only an offer can settle which of them applies to COMP.

**Negotiation matters.** Maryland received 59.6 % off the list price of Ivalua ([award](https://procurement.maryland.gov/wp-content/uploads/sites/12/2025/06/DGS-OSP-ICPA-POD-for-NASPO-Ivalua-eProcurement-solutions-and-services-signed.pdf)). The contract prices used here are already negotiated.

### Cross-check with other contracts

| Contract or source | Size | Fee per year | Kind |
| --- | --- | ---: | --- |
| [Los Angeles County](https://file.lacounty.gov/SDSInter/bos/supdocs/207596.pdf), Ivalua, 2025 | 120,000 employees, 38 departments | USD 1,225,471, from year 4 USD 1,956,224 | Signed. Implementation USD 11,790,000 |
| [Ceiling for US states](https://s3.us-west-2.amazonaws.com/naspovaluepoint/1764614071_PA4883%20Ivalua%20PA%20Final%20-%20UDOT%20%281%29%20%285%29%20%281%29.pdf), Ivalua | Small state | USD 1,300,000 on average | Signed. Upper limit, implementation USD 2,340,000 |
| [Market estimate](https://vendorbenchmark.com/vendors/ivalua-procurement-pricing), Ivalua | 500 to 1,200 users, full suite | USD 780,000 to 1,600,000, median of all full suites 680,000 | Estimate |
| [Arbitration](https://jusmundi.com/fr/document/decision/en-zycus-inc-v-robertshaw-controls-company-final-award-friday-1st-september-2023), Zycus | 30 expert users | USD 225,000 | Signed, small customer |
| [Coupa](https://procuretechguide.com/procurement/coupa-pricing/) | More than 5,000 employees | USD 800,000 to 2,000,000 | Estimate |

The base values lie between these amounts. Los Angeles shows the risk: this large public body pays almost ten times the first yearly fee for the implementation.

## Implementation by the provider

Once, before reserve.

{{implementation}}

Basware sells the set-up separately and gives no amount, so it is a judgement. Each year {{change_percent}} % of the implementation is added for changes and upgrades. The reserve is 20 % as for own software.

## Work at COMP

A SaaS service takes over the screens, the workflow, the reading of invoices and the operation. It does not take over PSFT, KYRIBA, HRTB, the tax rules of 20 countries or the tests.

{{work}}

The functional gaps are different: Zip needs goods receipt, catalogues and matching in depth, Basware needs sourcing and contracts. Both need the approval by PROJ_CODE and the budget check in the way COMP decided.

## Team at COMP

{{staff}}

Administrators replace the developers and the platform team. Everybody else stays: somebody has to own the process, keep the tax rules up to date and help the users. The cost for own software includes the on-call duty.

## Yearly view

Year 0 is the build up to the end of the pilot in MOTHER. The provider charges a fee from signature. {{first_year_percent}} % of the full fee is used for year 0, as Los Angeles agreed. The fee then rises by {{increase_percent}} % per year above inflation.

### Ivalua

{{years_ivalua}}

### Zycus

{{years_zycus}}

### Zip

{{years_zip}}

### Basware

{{years_basware}}

## What changes the result

Total over the build and five years, EUR million. One input changes, all others stay. The lowest value of each line is in bold.

{{sensitivity}}

- **Ivalua is never the cheapest**, not even with twice the days for own software.
- **Zip and own software in the cloud change places** with small changes. If Zip charges per user, it costs EUR 1.5 million more.
- **The build risk is the weak point of own software.** With 30 % more days Basware is slightly cheaper, with twice the days Zycus too.
- **After year 5** the fee continues to rise, while own software keeps its running costs. The longer the use, the better for own software.

## What the services can do

Read from public documents, not tested. "Ask" means that the documents read do not answer it.

| Requirement of COMP | Own software | Ivalua | Zycus | Zip | Basware |
| --- | --- | --- | --- | --- | --- |
| Requisition, approval, order | Yes | [Yes](https://s3.us-west-2.amazonaws.com/naspovaluepoint/1716922693_Ivalua%20PA%20&%20Exhibits%20-%20Executed.pdf) | [Yes](https://www.zycus.com/solution/procure-to-pay/e-procurement-software) | [Yes](https://stackregret.com/best-procure-to-pay-software/) | [Yes](https://www.applytosupply.digitalmarketplace.service.gov.uk/g-cloud/services/454044914140617) |
| Invoice against order and receipt | Yes | [Yes](https://file.lacounty.gov/SDSInter/bos/supdocs/207596.pdf) | [Yes](https://stackregret.com/best-procure-to-pay-software/) | Ask, [not named by Zip](https://stackregret.com/best-procure-to-pay-software/) | [Yes, against orders](https://www.applytosupply.digitalmarketplace.service.gov.uk/g-cloud/services/657305259918083) |
| Sourcing | Yes | [Yes](https://s3.us-west-2.amazonaws.com/naspovaluepoint/1716922693_Ivalua%20PA%20&%20Exhibits%20-%20Executed.pdf) | [Yes](https://stackregret.com/best-procure-to-pay-software/) | [Yes](https://zip.com/customers/northwestern-mutual) | Not in the offer |
| Connection to PSFT | To be built | [Connector named](https://sebtroz.com/ivalua/implementation/erp-integration), content not stated | [Not named](https://www.zycus.com/integration-ecosystem) | [One customer connected by API](https://zip.com/customers/northwestern-mutual), [no standard connector listed](https://zip.com/integrations) | Ask |
| Approval by PROJ_CODE, chain from HRTB | Yes | Ask | Ask | Ask | Ask, [no customisation](https://www.applytosupply.digitalmarketplace.service.gov.uk/g-cloud/services/454044914140617) |
| Approved platform in France | Through GENERIX | Through GENERIX | [To be confirmed](https://janus.zycus.com/glossary/france-e-invoicing-mandate) | Through [SOVOS](https://zip.com/subprocessors) or GENERIX | Yes, on the [official list](https://www.impots.gouv.fr/je-consulte-la-liste-des-plateformes-agreees) |
| Availability above 97.5 % | Above 99 % expected | [99.80 %](https://s3.us-west-2.amazonaws.com/naspovaluepoint/1716922693_Ivalua%20PA%20&%20Exhibits%20-%20Executed.pdf), with credits | [99 %](https://www.airliquide.com/sites/airliquide.com/files/2022-08/dps_zsn_digital-asset-protection-with-airliquide.pdf) | Ask | [99 % or 99.5 %](https://www.applytosupply.digitalmarketplace.service.gov.uk/g-cloud/services/454044914140617) |
| Place of the data | Paris, Frankfurt, Montréal | [France and Canada possible](https://sebtroz.com/ivalua/ivalua-security-and-compliance) | Ask | [USA, Germany, Australia](https://zip.com/subprocessors) | [European Economic Area](https://www.applytosupply.digitalmarketplace.service.gov.uk/g-cloud/services/454044914140617), no choice |
| Copy in Canada | Yes | Ask | Ask | Ask | Through COMP's archive |
| Log that nobody can change unnoticed, proof outside the provider | Yes, hash chain and timestamp | Only through COMP's archive | Only through COMP's archive | Only through COMP's archive | Only through COMP's archive |

Ivalua, Zycus and Zip are not on the official French list (state of the file read on 30 December 2026). GENERIX, Basware and SOVOS are. With a provider that is not on the list, COMP keeps GENERIX, as planned. Tax has to confirm this.

## What money does not show

| Topic | Own software | Bought service |
| --- | --- | --- |
| Main risk | Build takes longer, few people know the system | Dependence on one provider, higher price at renewal |
| Time to the first ENT | About 12 months | Ask. PSFT and the tax rules take time in both cases |
| Evidence for auditors | Complete, in COMP's own database | Report of the provider's auditor, plus the daily export to COMP's archive |
| Changes | COMP decides and pays developers | The provider decides on its releases. Special wishes cost extra or are not possible |
| Law of other countries | Depends on the cloud provider, see [IT setup](12-it-setup.md) | Legal has to assess the US CLOUD Act for each provider and its owners |
| New rules, for example e-invoicing in further countries | COMP has to follow them | The provider does this for all customers. A real advantage |
| End of use | Code and data belong to COMP | Export of all data, new project, new training. Not in the calculation |

## Questions for the tender

A provider that fails one of the first five questions is out.

1. Which customer of similar size runs your service with PSFT today, and may we call them?
2. Can approval follow our rules: project owner by PROJ_CODE alone up to EUR 25,000, managers from HRTB, substitutes, second person?
3. Can we export every log entry and every original document every day, complete and in an open format?
4. Can your administrators change or delete a log entry, and how would we notice?
5. Where are the data and the support staff, for France and for Canada? Can access from other countries be excluded?
6. Fixed price for five years for 15,000 users, 250,000 invoices, 35 ENTs, 20 countries: which modules, languages and test systems are included?
7. Maximum increase per year and at renewal, in writing.
8. Fixed price for the implementation with PSFT, KYRIBA, HRTB and GENERIX. What do upgrades cost?
9. Availability per month with credits, time to recover, loss of data at most. Compare with the [IT setup](12-it-setup.md#availability).
10. End of contract: format, period and price of the export.

## Not included

| Item | Why |
| --- | --- |
| Fees of GENERIX | Left out for own software too. Basware could replace GENERIX, which would improve its result |
| PeopleSoft eProcurement | The third option besides make and buy, compared by function in [framework evaluation](02-framework-evaluation.md#compared-with-peoplesoft-eprocurement). Oracle's price for COMP is not known |
| Internal time for training | About {{train_hours}} hours or EUR {{train_cost}} million, assumed equal |
| Fees for suppliers, AI functions, more languages or test systems | Not known before an offer |
| End of the contract | Export and change to another system. Not known before an offer |
| Loss of the work done if COMP changes later | Depends on the date |
| Benefits | As in the [business case](13-business-case.md#not-included): a comparison of costs |

## Method

| Topic | Rule |
| --- | --- |
| Same as for own software | Load, day rates, salaries, rollout, reserve, discount rate of 8 %, year 0 plus five years |
| Increase of the fees | Contracts allow 5 % per year. The calculation uses constant prices, so only the part above 2 % general inflation counts |
| Low and high | All inputs at once. The ranges of all six overlap |
| Currency | EUR 1 = USD 1.0662 = GBP 0.83415, European Central Bank, 29 December 2026 |
| Bias | The days for own software were estimated by the author of the concept, without an offer. This can favour own software. The tender corrects it |

## Calculate it again

The numbers come from [the inputs for buying](parts/14-inputs.csv), [the shared inputs](parts/13-inputs.csv) and [one program](../tools/buy_case.py). Python alone is enough:

```
python tools/buy_case.py --set sub_ivalua=700000 --set impl_ivalua=900000     # totals with an offer
python tools/buy_case.py                                                      # after a change in the list: write the document
```

Put the binding offers into the list as soon as they exist. The document then shows the decision with real prices.

## All inputs

Three values mean low, base and high. "Judgement" marks what no source gives.

{{inputs}}
