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
