# IT setup: cloud and on premises

Version 1.0, 30 December 2026. This document specifies two complete setups for the [target system](05-technical-specification.md). The costs of both are in the [business case](13-business-case.md).

## The whole in one picture

| Topic | Alternative 1: cloud | Alternative 2: on premises |
| --- | --- | --- |
| Place | Paris region of a cloud provider, three separate data centres (zones) | Main site with 4 servers, second site with 3 servers |
| Program | The same containers on Kubernetes | The same containers on Kubernetes |
| Database | Managed PostgreSQL in two zones, automatic failover | PostgreSQL on own servers, three copies, automatic failover |
| Backups | Three copies, one in another country and locked | Three copies, one outside both sites and locked |
| One server fails | Users notice nothing or up to about two minutes | The same |
| The whole site fails | Restore in Frankfurt within 24 hours | Second site takes over within 4 hours |
| Expected availability | About 99.5 % | About 99.2 % |
| Peak load | 9 servers, 3 of them only in office hours | All servers run all the time |
| Own work for the platform | 1.5 full-time posts | 2.5 full-time posts |
| Delivery time before the setup can start | None | Servers, racks, line between the sites |
| Build and five years | EUR {{cloud_total_base}} million | EUR {{onprem_total_base}} million |

Both alternatives meet the requirements below. **The recommendation is the cloud**: less work, less money, and it can grow at any time. On premises makes sense if COMP already runs Kubernetes and PostgreSQL at two sites, or if legal excludes providers from outside the EU and no European provider is wanted either.

The application does not depend on one alternative. It uses only PostgreSQL, S3 storage and Kubernetes, so a later move needs a new platform but no new program.

## Requirements

Given by COMP on 30 December 2026.

| Topic | Requirement | Used in the design |
| --- | --- | --- |
| Security | Secure access, constant backups, possibility to roll back | Chapters [Access](#access), [Protection](#protection), [Backup](#backup), [Roll-back](#roll-back) |
| Availability | More than 97.5 % | At most 219 hours of downtime per year or 18 hours per month, all day and night |
| Potential users | 15,000 | 4,000 managers and approvers, up to 400 in procurement, up to 400 in accounting, {{requesters}} who only request |
| Peak | 3,500 users in one hour | All 3,500 active at the same moment, which is the worst case |

Two values differ from the first brief: it named 2,500 managers and an availability above 99 %. The new values apply. The design is expected to stay above 99 % in both alternatives. Values below without a source, such as times and periods, are proposals of this document. COMP confirms them in step 1.

Also valid: payment only through PSFT and KYRIBA, evidence that cannot be changed, a copy of the Canadian records in Canada, retention for ten years ([Compliance](07-compliance.md)).

## Sizing

### Computing power

{{load}}

| Part | Instances at the peak | Instances at night | Size of one | vCPU at the peak |
| --- | ---: | ---: | --- | ---: |
| P2P service | {{pods}} | 4 | 2 vCPU, 4 GB | 28 |
| Workers | 2 | 2 | 2 vCPU, 4 GB | 4 |
| Text recognition | 2 | 1 | 2 vCPU, 4 GB | 4 |
| Flowable | 2 | 2 | 2 vCPU, 4 GB | 4 |
| Keycloak | 2 | 2 | 2 vCPU, 2 GB | 4 |
| Entry point, monitoring, certificates | several | several | | 6 |
| **Total** | | | | **50** |
| PostgreSQL | 1 active, 1 or 2 copies | the same | 8 vCPU, 32 GB, 500 GB SSD | 8 each |

The [technical specification](05-technical-specification.md#sizing) shows the same values in short.

**Condition: 50 ms of computing time per call.** The prototype does not reach this everywhere. Measured with its 45 demo purchases:

| Page or call | Computing time |
| --- | ---: |
| Budgets | 34 ms |
| One purchase | 54 ms |
| Contracts | 58 ms |
| Controls | 88 ms |
| List of all purchases | 469 ms |
| Start page with open work | 520 ms |

The two lists load every purchase one by one and would become slower with every new one. They have to be rewritten with pages of 50 rows and one database query each. This is part of the work on the database access (work package 1 of the [business case](13-business-case.md#software)). No hardware can replace it.

### Database

The event log is written strictly one entry after the other. This was the open question about the size of the database, so it was measured with the functions of this repository:

| Writers at the same time | PostgreSQL 18.7, entries per second | PostgreSQL 19.0, entries per second | Slowest 5 % (18.7) |
| ---: | ---: | ---: | ---: |
| 1 | 5,244 | 5,029 | above 0.2 ms |
| 8 | 5,636 | 5,467 | above 2.8 ms |
| 32 | 4,366 | 4,667 | above 14.1 ms |
| 64 | 3,906 | 3,870 | above 28 ms |

Needed at the peak: about {{events}} entries per second. The test ran on a small machine with 2 processors, local disk and without a copy. A copy that confirms every write takes longer: with 5 ms per confirmation about 200 changes per second remain. About 6 are needed. The [load test](https://github.com/syrom/P2P-concept/issues/19) has to confirm this on the real setup.

### Storage

| Data | Per year | After five years |
| --- | ---: | ---: |
| Original documents, offers, contracts | 325 GB | {{docs_5y}} TB |
| of these Canada, about 20 % | 65 GB | 0.3 TB |
| Event log | {{log_gb}} GB | 9 GB |
| Database in total | | Below 100 GB, 500 GB planned |

### Network

The peak needs about {{mbit}} Mbit/s to the users. Every usual company line carries this.

## Alternative 1: cloud

Reference: Amazon Web Services (AWS) in Paris. The same setup exists at Azure and OVHcloud, see [Choice of the provider](#choice-of-the-provider).

```mermaid
flowchart TB
  U["15,000 users in COMP's network"] --> VPN["Two encrypted connections"]
  S["PSFT, KYRIBA, HRTB"] <--> VPN
  VPN --> LB["Load balancer with web application firewall"]
  subgraph PAR["Paris region, three zones, private network"]
    LB --> K["Kubernetes: P2P service, workers, Flowable, Keycloak<br/>6 servers always, 3 more at peak times"]
    K --> DB1[("PostgreSQL active, zone A")]
    DB1 -- "every write confirmed" --> DB2[("PostgreSQL copy, zone B")]
    K --> O[("Documents, locked against deletion")]
  end
  K --> OUT["GENERIX, timestamp service"]
  DB1 --> F[("Frankfurt: database changes every few minutes, documents at once. Separate account, locked")]
  O --> F
  O --> C[("Montréal: records of the Canadian ENTs")]
```

### Parts

| Part | Specification | Number |
| --- | --- | --- |
| Accounts | Separate for production, test and development, backup, security log | 4 |
| Kubernetes | Managed control plane, private access only | 1 per environment |
| Servers, production | 8 vCPU, 32 GB, 100 GB disk, spread over three zones | 6 always, 3 more on working days for 12 hours |
| Database, production | db.m7g.2xlarge: 8 vCPU, 32 GB, 500 GB SSD, two zones, PostgreSQL 18 | 1 |
| Documents | S3 with versions and lock (compliance mode) until the retention period ends | 1 per region |
| Load balancer and firewall | Internal address, rules against common web attacks, limit of calls per user | 1 |
| Way out | NAT gateway per zone, list of allowed addresses | 3 |
| Connection to COMP | Encrypted site-to-site connections to two routers of COMP | 2 |
| Keys and secrets | Own keys in the key service, secrets with automatic change | about 10 keys, 50 secrets |
| Monitoring | Logs, metrics, alarms, threat detection, audit trail of all administrators | all accounts |
| Test | 3 servers with 4 vCPU and 16 GB, small database in two zones, always on | 1 |
| Development | The same servers, small database in one zone, office hours only | 1 |

**If one zone fails**, 4 of 6 or 6 of 9 servers remain and the missing ones start again in the other zones. At the peak 48 of 50 vCPU remain at once, so pages become slower for some minutes, but the system works.

**PostgreSQL version.** AWS offers version 18.7 for production and 19 only as a preview ([AWS](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-release-calendar.html)). The database scripts and all database tests of this repository ran without error on 18.7. They also install with a user who is not a superuser, as managed services require. Start with 18, change to 19 later.

### Choice of the provider

A decision for COMP. The basket for the price is the same: 6 servers, highly available PostgreSQL, control plane, one-year commitment where offered, without storage at AWS and Azure.

| | A: AWS | B: Azure | C: OVHcloud |
| --- | --- | --- | --- |
| Basket per month | EUR {{basket_aws}} | EUR {{basket_azure}} | EUR {{basket_ovh}}, 640 GB storage included |
| Regions | Paris, Frankfurt, Montréal | Paris, Frankfurt, Toronto | Paris, Strasbourg or Gravelines, Beauharnois (Québec) |
| For it | Every part priced and checked in detail in this document | Good if COMP's sign-in and contracts are already with Microsoft | European owner, outside the direct reach of US law |
| Against it | US company, subject to the CLOUD Act | The same | More own work for firewall, monitoring and separation of accounts |

The US CLOUD Act can oblige US providers to hand over data, wherever it is stored ([18 U.S.C. § 2713](https://www.law.cornell.edu/uscode/text/18/2713)). The French data protection authority considers the risk generally limited for data that is not sensitive, and recommends certified European clouds for the most sensitive data ([CNIL](https://cnil.fr/en/cloud-risks-european-certification-allowing-foreign-authorities-access-sensitive-data)). This system holds names, purchases and bank accounts of suppliers, no health data. Legal has to confirm the assessment.

**Recommendation: A**, or B if COMP already has a contract with Microsoft for its servers. C if legal or the works council rejects a US provider. The price difference is about EUR 900 to 1,100 per month and should not decide.

## Alternative 2: on premises

```mermaid
flowchart TB
  U["15,000 users in COMP's network"] --> FW1
  S["PSFT, KYRIBA, HRTB"] <--> FW1
  subgraph M["Main site: one rack, 4 servers"]
    FW1["Two firewalls"] --> LB1["Load balancer with web application firewall"]
    LB1 --> K1["Kubernetes: P2P service, workers, Flowable, Keycloak"]
    K1 --> P1[("PostgreSQL: active and one copy")]
    K1 --> C1[("Documents on Ceph, three copies, locked")]
  end
  subgraph T["Second site: one rack, 3 servers"]
    P2[("PostgreSQL copy")]
    C2[("Documents on Ceph")]
    K2["Test and development, takes over in a disaster"]
    B[("Backup server, locked")]
  end
  P1 -- "changes at once, not waiting" --> P2
  C1 --> C2
  P1 -- "changes every five minutes" --> B
  B --> X[("Third copy outside: object storage in the EU, locked")]
  B -- "Canadian ENTs" --> Y[("Copy in Beauharnois, Canada")]
```

### Parts

| Part | Specification | Number |
| --- | --- | --- |
| Server | 1 processor AMD EPYC 9254 with 24 cores, 192 GB memory, 2 × 3.84 TB NVMe for documents, 2 × 1.92 TB NVMe for the database, 2 × 480 GB for the system, 2 × 25 Gbit/s, security chip. EUR {{server_price}} each | 4 main, 3 second site |
| Backup server | 16 cores, 128 GB memory, 4 × 22 TB hard disks mirrored (44 TB usable), own sign-in, no access from the servers it protects | 1, second site |
| Firewall | Two per site, one takes over from the other, intrusion prevention with updates | 4 |
| Switch | 48 × 25 Gbit/s, two per site, every server connected to both | 4 |
| Rack | 42 units, 4 kVA, two power feeds with battery and generator, locked, camera, fire suppression | 1 per site |
| Connection between the sites | 1 Gbit/s, encrypted, second way through COMP's network | 1 |
| Kubernetes | RKE2 with Rancher Prime, one cluster per site | 2 |
| Database | CloudNativePG: active, one copy that confirms every write, one copy at the second site | 3 instances |
| Documents | Ceph with S3 interface and object lock, three copies on different servers. Main site 30.7 TB raw, about 7.7 TB usable | 2 |
| Load balancer | HAProxy with a shared address, web application firewall with the OWASP rules | 2 per site |
| Secrets | OpenBao, three instances. A hardware module for the keys is an option and not in the price | 1 per site |
| Monitoring | Prometheus, Grafana, central log, copies to COMP's security monitoring | 1 per site |

**Reserve.** Main site: 4 servers with 192 vCPU (two per core). Needed are about 100: 50 for the application, 16 for two database instances, 20 for storage, 10 for the system. If one server fails, 144 remain. Second site: 144 vCPU, 96 after the loss of one server. This is just enough for the full load in a disaster while test and development stand still.

**Distance of the sites.** Different buildings, different power supply, no common flood or fire risk. 10 to 100 km is a good range. The second site does not confirm every write, so the distance does not slow down the users.

**Hardware life.** Five years. The renewal in year 6 is not in the five-year costs. Memory is expensive at present, see [business case](13-business-case.md#what-changes-the-result).

## Access

| Who | Way | Conditions |
| --- | --- | --- |
| Employees | COMP's network or COMP's existing remote access, then web page over TLS 1.3 | Single sign-on with a second factor, session ends after 30 minutes without activity and after 10 hours at the latest |
| Approvers | The same, also on the telephone | Second factor again for approvals above EUR 100,000 |
| Suppliers | No access to the system | Orders and invoices travel by GENERIX, Peppol or email |
| PSFT, KYRIBA, HRTB, GENERIX | Defined addresses only | Certificates on both sides, one technical user per partner with the smallest rights |
| Platform administrators | Protected jump access, never directly | Separate account, FIDO2 key, rights for at most 4 hours after a request with a reason, session recorded |
| Developers | Test and development only | No production data. Invented or anonymised data in the test |
| Emergency | Two sealed accounts | Two people together, alarm to internal audit, report within one working day |
| Internal audit | Reading access, role `p2p_audit` | Changes are impossible |

No address of the system is reachable from the internet. The system itself opens the connections to GENERIX and the timestamp service.

**Leaving and changes.** HRTB is the only source. A person who leaves is locked at the next transfer, at the latest after 24 hours, urgent cases at once by hand. Roles are compared with HRTB every quarter.

**Separation of duties for administrators.** Whoever manages the database cannot manage the backups. Whoever changes the program cannot release it alone. An administrator of the database could still change data directly. The hash chain and the hourly outside timestamp make this visible ([Audit and approval](AUDIT_and_APPROVAL.md)).

## Protection

| Layer | Measure | Cloud | On premises |
| --- | --- | --- | --- |
| Network | Separate zones for entry, application, database, administration, backup. Everything not allowed is refused | Private networks, security groups, network rules in Kubernetes | Firewalls, VLANs, network rules in Kubernetes |
| Data in transit | TLS 1.3 to the users, certificates on both sides between the parts | Provider certificates and service certificates | COMP's certificate authority and OpenBao |
| Data at rest | Everything encrypted, keys changed every year | Key service with COMP's own keys | Disk encryption with security chip, OpenBao |
| Application | Rights checked in Python and again by the database for each row, limits for file size and calls, uploads checked for malware before anybody opens them | Same | Same |
| Program | Every change by pull request, tests, signed image, list of all packages. Only signed images start | Same | Same |
| Servers | Minimal system, no direct sign-in, critical patches within 7 days, others within 30 | Provider images, replaced every month | Monthly patch day, one server after the other |
| Detection | Central log, alarms to COMP's security team around the clock | Threat detection, audit trail in a separate account | COMP's security monitoring |
| Test from outside | Penetration test before go-live and every year | Same | Same, with the sites |

Assumption: COMP has a security monitoring team and first-level support. Neither is in the costs.

## Backup

Rule: at least three copies, on two kinds of storage, one at another place, one that nobody can delete, also not an administrator.

| What | How often | Kept | Cloud | On premises |
| --- | --- | --- | --- | --- |
| Database, every change | Continuous | 35 days | Paris and Frankfurt | Second site and backup server |
| Database, full copy | Every night | 35 days | Paris and Frankfurt | Backup server and outside |
| Database, monthly copy | Every month | 13 months | Locked vault in a separate account | Locked storage outside |
| Documents | At once, with all versions | Until the retention period ends | Paris and Frankfurt | Both sites and outside |
| Canadian records | Every night | As the originals, six years at least | Montréal | Beauharnois |
| Hourly seals and timestamps | Every hour | Ten years | Separate account | Outside |
| Settings, processes, program | With every change | Always | Git and image store, copy in the backup account | Git and image store, copy on the backup server |
| Keys and secrets | With every change | As long as data needs them | Key service in two regions | Two sealed copies at two places |

**Locked** means: the storage itself refuses to delete before the end of the period. At AWS the vault lock in compliance mode cannot be removed by anybody after a short waiting period, also not by the main account ([AWS](https://docs.aws.amazon.com/aws-backup/latest/devguide/vault-lock.html)). Copies of the database and its changes to another region are a standard function ([AWS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ReplicateBackups.html)). OVHcloud offers object lock as well ([OVHcloud](https://docs.ovhcloud.com/en/guides/storage-and-backup/object-storage/s3-faq)).

**Data protection.** Deleted personal data disappears from the last backup after 13 months. This belongs into the record of processing activities.

**A backup counts only after a restore.** Every quarter: restore to an empty environment, run `verify_event_log()` and `verify_seals()`, compare the last seal with its outside copy, open 50 random documents, measure the time. Internal audit receives the report.

## Roll-back

| Case | Way back | Time | Loss |
| --- | --- | --- | --- |
| Wrong entry of a user | Correction or cancellation in the system. Nothing is deleted | Minutes | None |
| Faulty release | Start the previous image. New versions go live server by server and stop by themselves when errors rise | 10 minutes | None |
| Faulty change of the database | Changes are made in two releases: first add, later remove. The previous program still runs | 10 minutes | None |
| Wrong rule or limit | Set the previous dated version, release by a second person | Minutes | None |
| Faulty process version | New purchases use the previous version. Running ones stay on theirs | Minutes | None |
| Damaged data, attack with encryption | Restore to a chosen minute of the last 35 days in a new database, check chain and seals, then switch | 4 to 8 hours | Entries after the chosen minute |
| Total loss | Restore from the locked copy | Up to 24 hours | See the next table |

**Special case: going back in time.** After a restore to an earlier minute, PSFT may hold vouchers this system no longer knows. Therefore:

1. Stop the workers before the restore, so that no message leaves.
2. Restore and check the event log.
3. Compare all vouchers in PSFT with the outgoing messages, with the function for the [daily comparison](06-integrations.md#daily-comparison).
4. Enter missing vouchers as findings. An accountant decides each one.
5. Start the workers. The unique key of each message prevents double vouchers.
6. Write the restore itself into the event log and set a new seal.

## Availability

| Target | Cloud | On premises |
| --- | --- | --- |
| Required | More than 97.5 % | More than 97.5 % |
| Loss of one server or zone: interruption | At most 2 minutes | At most 2 minutes |
| Loss of one server or zone: data loss | None | None |
| Loss of the whole site or region: running again | 24 hours | 4 hours |
| Loss of the whole site or region: data loss | At most 15 minutes | At most 5 minutes |
| 95 % of the calls answered in | 1 second | 1 second |

Estimated hours of downtime per year. The values are judgement and have to be replaced by measured ones in the first year:

| Cause | Cloud | On premises |
| --- | ---: | ---: |
| Planned maintenance at night or on weekends | 12 | 24 |
| Short failovers | 1 | 1 |
| Faults of the provider or of hardware, power, cooling | 8 | 12 |
| Own mistakes in releases and settings | 16 | 24 |
| COMP's network or sign-in | 8 | 8 |
| Loss of the whole site, once in ten years | 2.4 | 0.4 |
| **Total** | **47** | **69** |
| **Availability** | **99.5 %** | **99.2 %** |
| Hours left until 97.5 % | 172 | 150 |

What the provider promises: PostgreSQL in two zones 99.95 % ([AWS](https://aws.amazon.com/rds/sla/)), Kubernetes 99.95 % ([AWS](https://aws.amazon.com/eks/sla/)), servers in several zones 99.99 % ([AWS](https://aws.amazon.com/compute/sla/)), documents 99.9 % ([AWS](https://aws.amazon.com/s3/sla/)). Multiplied this is 99.79 % or about 18 hours per year. The load balancer and the lines to COMP are not in this figure. A breach only leads to a credit note, not to compensation.

**A second full site in the cloud is not needed.** One loss of the whole region with 24 hours uses only a ninth of the allowed 219 hours. If COMP later wants more than 99.5 %, a running copy in Frankfurt is the next step.

If PSFT, KYRIBA or GENERIX stand still, users go on. Messages wait and are sent later. This does not count as downtime.

## Operation

| Task | How often | Cloud | On premises |
| --- | --- | --- | --- |
| Alarms, on-call duty | Always | Platform team | Platform team |
| Security patches of the servers | Monthly, critical ones within 7 days | New images, automatic replacement | One server after the other |
| Kubernetes | Three upgrades per year | Control plane by the provider, servers by COMP | All by COMP |
| PostgreSQL | Small updates every quarter, new main version every two years | Provider, at a time chosen by COMP | COMP |
| Firmware, disks, firewalls | Quarterly | Not needed | COMP and supplier |
| Capacity | Monthly report, decision every year | Change of a setting | Order with several months of lead time |
| Restore test | Quarterly | COMP | COMP |
| Exercise: loss of the site | Yearly | Restore in Frankfurt | Switch to the second site and back |
| Load test with 3,500 users | Before each go-live wave and yearly | Second full environment for some days | Second site |
| Access review, penetration test | Quarterly, yearly | COMP, outside tester | COMP, outside tester |

## Environments

| Environment | Purpose | Data | Size |
| --- | --- | --- | --- |
| Development | Programming | Demo data | Small, office hours |
| Test | Acceptance, interfaces to the test systems of PSFT and KYRIBA, training | Invented or anonymised | Small, always on |
| Production | Operation | Real | Full |
| Load and restore test | Only when needed | Restored copy, same protection as production | Full |

Everything is described as code and stored in Git: networks, servers, databases, rights. An environment can be rebuilt from there. Nobody changes production by hand.

## Steps and acceptance

| Step | Cloud | On premises | Accepted when |
| --- | --- | --- | --- |
| 1. Decide | Provider, contract for data processing, privacy impact assessment including Québec | Sites, order of hardware, the same assessment | Signed by IT, legal and data protection |
| 2. Foundation | Accounts, networks, keys, connection to COMP | Racks, power, network, firewalls | Network test: only allowed connections work |
| 3. Platform | Kubernetes, database, storage, monitoring | The same, on own servers | All test cases of [docs/09](09-test-cases.md) run there |
| 4. Backup | Copies and locks, first restore | The same | A full restore passes all checks. An administrator tries to delete a locked copy and fails |
| 5. Load | Test with 3,500 users | The same | 95 % of the calls below 1 second, processors below 65 % |
| 6. Failure | Switch off one server, one zone, the database | One server, one switch, one firewall, the database, the main site | Times of the table [Availability](#availability) are met, no entry lost |
| 7. Security | Penetration test, access review | The same | No open finding of high severity |
| 8. Go-live | Pilot in MOTHER, then the waves of the [roadmap](10-roadmap.md) | The same | First monthly closing without open findings |

## Open points

| Point | Who decides | Needed for |
| --- | --- | --- |
| Alternative 1 or 2 ([issue 54](https://github.com/syrom/P2P-concept/issues/54)) | COMP | Everything |
| Provider A, B or C | COMP with legal | Alternative 1 |
| Where PSFT runs, and which lines exist from there | IT of COMP | Connection, alternative 1 |
| Existing sites, Kubernetes and PostgreSQL teams | IT of COMP | Alternative 2 and its price |
| Sign-in service and second factor of COMP | IT of COMP | [Issue 18](https://github.com/syrom/P2P-concept/issues/18) |
| Assessment of the CLOUD Act and of the storage outside Québec | Legal | Both |
| Copy in Canada: scope and frequency | Legal and tax | [Issue 20](https://github.com/syrom/P2P-concept/issues/20) |
