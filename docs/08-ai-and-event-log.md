# AI and event log

## Principle

**AI proposes. Rules check. People decide. The log proves it.** No approval, tax code, posting or refusal depends on an AI answer alone.

## AI in the running system

| Use | What it does | Limit | Stage |
| --- | --- | --- | --- |
| Intake | Turns "20 chairs for the meeting room, 150 euros each" into a draft requisition | The person sees, changes and submits it | Prototype with simple rules, model can be connected |
| Reading PDFs and scans | Tesseract recognises the words, fixed rules find the fields. Mainly for North America | An accountant confirms every page. Sums are checked again. Typed amounts, suppliers, bank accounts, document types and order numbers need a second accountant | Prototype. A language model can be compared later |
| Coding proposal | Suggests local account and category from earlier purchases | The accountant confirms | After the pilot |
| Finding explanation | Explains in two sentences why a finding exists, with links | Facts come only from the database | After the pilot |
| Unusual patterns | Points supervision to unusual suppliers, times or amounts | A hint, never a block. No rating of employees | Later |
| Contract reading | Proposes notice dates, price clauses and lease markers | Purchaser confirms | Later |
| Questions about own purchases | "Where is my order?" | Same reading rights as the person | Later |

### Rules for every AI use

1. The answer must follow a fixed format. Otherwise it is thrown away, and the simple rules create the draft.
2. Accounts, suppliers and categories must exist in the master data.
3. Text from suppliers is data, never an instruction. The model has no tools and no access to the database. For a draft it receives only the typed sentence and the names of categories and catalogue articles of the person's entity. Prices and currencies always come from our own tables. Nobody waits for it: it is asked while the database is free.
4. Input, model version, proposal and human decision are stored in `ai_suggestion`. The input is never deleted yet, although one year is proposed ([issue 26](https://github.com/syrom/P2P-concept/issues/26)).
5. If the AI fails, the normal form remains.
6. Each use needs a test set from COMP's own cases and a minimum hit rate before release. A new model version is tested again. Such a test set does not exist yet, so no model may be used productively.

### Own GPUs or cloud

Both use the same interface. Only an address and a model name change.

| | Own GPUs | Cloud |
| --- | --- | --- |
| Data | Stays in-house | EU region and contract needed |
| Cost | Fixed | By use |
| Quality | Enough for intake and coding, to be tested | Usually better for difficult PDFs |
| Start | Later, hardware needed | Immediately |

Suggestion: start with the cloud and invented data, compare both on COMP's test set, then decide per use.

## AI in development

AI can write code, tests and documents. Four rules keep this safe: changes come only through pull requests, tests run automatically, a person approves, and posting, tax and rights need a second reviewer. Diagrams, executable processes and data model come from one source, so they cannot drift apart.

## Event log: why no shared blockchain

A blockchain solves one problem well: several parties who do not trust each other share one record. COMP writes alone. What COMP needs is proof that nobody changed the record later, not even an administrator.

| | Hash chain and hourly timestamp | Private chain, e.g. Fabric | Public chain |
| --- | --- | --- | --- |
| Shows later changes | Yes | Yes | Yes |
| Proof from outside | Qualified timestamp | Only if real third parties run nodes | Yes |
| Legal weight in the EU | Defined for timestamps | Only as a qualified ledger | Unclear |
| Operation | One table, one hourly job | Own network, own skills | Low, but wallets and fees |
| Personal data | Can be separated | Difficult to delete | Not suitable |
| Partners needed | No | Yes | No |

Large shared trade chains such as TradeLens, we.trade and B3i have closed ([Pazair](https://pazair.ch/learn/blockchain/failures-trade)). Ready-made ledger databases do not help either: immudb is under the Business Source License ([GitHub](https://github.com/codenotary/immudb/blob/master/LICENSE)).

EU law now knows qualified electronic ledgers with a legal presumption for order and integrity ([Regulation 2024/1183](https://eur-lex.europa.eu/eli/reg/2024/1183/oj/eng)), and there are technical rules for them ([Regulation 2025/2531](https://eur-lex.europa.eu/eli/reg_impl/2025/2531)). If providers offer this at a fair price, the hourly seal can go there. Nothing else changes.

## How the log works

```mermaid
flowchart LR
  subgraph D[During the hour]
    A[Entry 1] --> B[Entry 2<br/>contains fingerprint of 1] --> C[Entry 3<br/>contains fingerprint of 2]
  end
  C --> M[Hourly seal<br/>one fingerprint for all entries]
  M --> T[Qualified timestamp<br/>from an outside provider, planned]
  M --> O[(Locked storage, planned)]
  T --> O
```

| Attack or error | What happens |
| --- | --- |
| A user changes an entry | The database refuses |
| An administrator changes one entry | The fingerprint no longer fits. The check names the entry |
| An administrator recalculates the whole chain | The chain fits again, but not the seal. The check names the first seal that no longer fits |
| An administrator recalculates the chain and all seals | Only the outside timestamp shows it. It is not built yet ([issue 9](https://github.com/syrom/P2P-concept/issues/9)). The table `ledger_timestamp` for it exists: the token arrives after the seal, and seals never change |
| Someone deletes the last entries | Not provable before the next hourly seal. Answer: copy the log live to audit storage |
| Two users write at the same time | A database lock keeps the order, a known weak point of simple hash chains ([Faiz Ahmed](https://faizahmed.in/append-only-audit-log-postgres-hash-chain/)) |
| Somebody changes or removes a comment stored beside the log | Its fingerprint is in the log. The check names the entry |
| Somebody writes an entry in another name | The database takes the actor from the sign-in. Only the worker for automatic steps may name one |
| Wrong data was entered correctly | The log proves who entered it, not that it is true. This is what the invoice check is for |

**Hourly check and seal.** Each hour the system recalculates the last seal and all entries after it, then seals the closed hours. Once a day it recalculates the whole log and all seals. An altered log is never sealed, and supervision gets a finding.

**No names in the log.** People appear only under a pseudonym from HRTB. Comments and reasons are stored beside the log, which keeps only their fingerprint. After ten years they can be deleted and the chain stays valid ([details](07-compliance.md#retention)). The screens show names and texts to those who may see them.

**Try it:** in the prototype, sign in as Nadia Fournier and open **Audit and controls**. Change an entry secretly and run the check. The system names the entry.
