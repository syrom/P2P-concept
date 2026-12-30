# Business case: cloud and on premises

Version 1.0, 30 December 2026. Costs of the two alternatives described in [IT setup](12-it-setup.md). All amounts without VAT, in prices of December 2026. The comparison with buying from a provider is in [buying from a SaaS provider](14-business-case-buy-alternative.md).

## Result

EUR million. In brackets: all inputs at their low and at their high value.

{{result}}

- **The cloud costs EUR {{diff_total}} million less** over the build and five years. On premises is {{diff_percent}} % more expensive.
- **Most of the money does not depend on this choice.** Software, rollout and the application team make up {{cloud_software_share}} % of the total in the cloud.
- **The cloud bill itself is small**: about EUR {{cloud_infra_k}} thousand per year. It would have to be {{break_even}} times as high before both alternatives cost the same.
- **The difference comes from** one more post in the platform team, subscriptions and support contracts, and hardware.

| Measure, average of five years | Cloud | On premises |
| --- | ---: | ---: |
| Total cost per invoice, build included | EUR {{cloud_per_invoice}} | EUR {{onprem_per_invoice}} |
| Running cost per invoice | EUR {{cloud_run_per_invoice}} | EUR {{onprem_run_per_invoice}} |
| Total cost per user and year, build included | EUR {{cloud_per_user}} | EUR {{onprem_per_user}} |

**How sure is this?** The prices of servers, cloud and subscriptions are list prices with a source. The number of working days is judgement, because no team has been chosen and no offer exists. This is why the range is wide. In all three cases the cloud is cheaper.

## Yearly view

Year 0 is the build up to the end of the pilot in MOTHER, about 12 months. Years 1 to 5 are operation. 30 % of the rollout work belongs to the preparation and the pilot in year 0, the other ENTs follow in year 1. If COMP spreads the rollout over two or three years, the sum hardly changes but the project team is needed longer.

### Cloud

{{years_cloud}}

### On premises

{{years_onprem}}

## Build costs

All build costs except the infrastructure before year 1 carry a reserve of 20 % (15 % in the low case, 25 % in the high case). It is added in the yearly view, not in the tables below.

### Software

Same for both alternatives. The prototype shows the functions, but it is not the production system. The packages come from the open points in the [roadmap](10-roadmap.md).

{{software}}

{{software_days}} days are the work of about {{software_team}} people for one year.

**Cross-check.** The prototype has about 12,100 lines (program, database, process generator, web pages). The old rule of thumb COCOMO gives 2.4 × 12.1^1.05 = 33 person-months for that size, about 600 days. The plan is higher because it includes interfaces, tax rules, tests and project management for a system in 20 countries, much of it work outside the program.

### Platform

{{platform}}

### Hardware, on premises only

{{hardware}}

### Rollout

Same for both alternatives.

{{rollout}}

## Running costs

### Cloud infrastructure

List prices of AWS in Paris, December 2026. Servers and database with a commitment of one year, without payment in advance.

{{cloud_run}}

### Infrastructure on premises

{{onprem_run}}

The price of a rented rack is also used if COMP has its own data centre, because space, power and cooling cost money there too.

### People

{{staff}}

One post costs the salary times 1.48, the average share of employer costs in France. During year 0 the project team does this work, so no posts are counted there. The platform team and the developers share the on-call duty. 2.5 posts are the minimum for it on premises.

### Other

| Item | EUR per year |
| --- | ---: |
| Penetration test | {{pentest}} |
| Qualified timestamps, 8,760 per year | {{tsa}} |

## What changes the result

Change of the total over the build and five years, EUR million. One input changes, all others stay.

{{sensitivity}}

- **The largest lever is the software and the team, not the hosting.** One developer more costs more than a doubled cloud bill.
- **If COMP already runs Kubernetes, PostgreSQL and two connected sites**, subscriptions and the line exist and the same team size as in the cloud is enough. On premises then still costs EUR {{existing_gap}} million {{existing_word}} than the cloud.
- **Hardware is expensive at present.** Memory prices rose about fourfold in 2026 and are expected to fall only from 2028 ([ServerMonkey](https://www.servermonkey.com/blog/december-2026-enterprise-it-market-update.html)). The sensitivity shows that this does not decide.
- **After year 5** new hardware is due on premises, about EUR {{hardware_net_k}} thousand at today's prices. The cloud has no such step.

## Not included

| Item | Why |
| --- | --- |
| Fees of GENERIX | Needed by law with or without this system, no public price |
| Licences of PSFT and KYRIBA | Exist already |
| Internal working time for training | About {{train_hours}} hours or EUR {{train_cost}} million at average labour cost, same for both. Shown here because it is real, but no payment |
| Working time of departments in the project | Depends on COMP. Usually considerable |
| First-level support, security monitoring, office space | Assumed to exist |
| AI for free-text requests | Optional. About EUR {{ai_cost}} per year for a European model in the cloud |
| Direct line to the cloud, hardware module for keys, second full site | Options, see [IT setup](12-it-setup.md) |
| Taxes, financing, accounting treatment | For COMP's finance department: which build costs are capitalised differs between cloud and own hardware |
| Benefits | Not asked for. Without them this is a comparison of costs, not a proof that the investment pays off |

## Method

| Topic | Rule |
| --- | --- |
| Period | Year 0 plus five years, the life of the hardware |
| Prices | Constant, December 2026. A yearly increase is one of the sensitivities |
| Discount rate | 8 %, payments at the end of each year, year 0 not discounted. COMP's treasury has to confirm the rate |
| Low and high | All inputs at once at their low or high value. This gives the outer limits, not the likely range |
| Currency | EUR 1 = USD 1.0662, European Central Bank, 29 December 2026 |
| Discounts | None. Large customers usually get some, for the cloud as for hardware |

## Calculate it again

Every calculated number in this document comes from [one list of inputs](parts/13-inputs.csv) and [one program](../tools/business_case.py). Python alone is enough:

```
python tools/business_case.py --set fte_dev=2 --set usd=0.95     # totals with other values
python tools/business_case.py                                     # after a change in the list: write both documents
```

`--set` shows the effect on the costs. The number of servers follows from the [sizing](12-it-setup.md#sizing) and is an input of its own (`c_nodes`, `c_nodes_peak`, `n_main`, `n_second`). A test compares the documents with the list for every pull request.

## All inputs

Three values mean low, base and high. One value is used in all cases. "Judgement" marks what no source gives. These are the points to discuss first.

{{inputs}}
