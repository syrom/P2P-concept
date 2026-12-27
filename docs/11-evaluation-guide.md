# Guide for evaluators

For colleagues of COMP who try the prototype on their own computer. COMP decided on 27 December 2026 that everybody uses a copy of their own. Nobody else sees your entries, and you can reset them at any time.

You need the written permission of the owner first, because all rights are reserved ([LICENSE](../LICENSE)).

## Start

Download the repository: [P2P-concept](https://github.com/syrom/P2P-concept), **Code**, **Download ZIP**. Unpack it and open a terminal in the unpacked folder.

| Way | For | Commands |
| --- | --- | --- |
| Container | Everything, also scanned invoices | `docker compose up --build` or `podman compose up --build` |
| Python 3.14 or later, Windows | Everything except reading of scans | `cd prototype`, `pip install -r requirements.txt`, `$env:P2P_DEMO="1"`, `python -m uvicorn app.main:app --port 8000` (PowerShell) |
| Python 3.14 or later, macOS and Linux | The same | `cd prototype`, `pip install -r requirements.txt`, `P2P_DEMO=1 python3 -m uvicorn app.main:app --port 8000` |

Then open <http://localhost:8000>. The first start needs the internet for the packages.

- **Licence of Docker Desktop:** it is free only for companies with fewer than 250 employees and less than USD 10 million revenue ([Docker](https://docs.docker.com/subscription/desktop-license/)). COMP needs a subscription for it, or another program such as [Podman Desktop](https://podman-desktop.io/docs/compose/running-compose).
- **Tested:** the automatic tests start the container with Docker on Linux. Podman, Windows and macOS have not been tested.
- **Your entries:** the container keeps them until you reset them. The Python way keeps them only until you stop the program.

## Try it

Choose a person at the top right. There is no password. **My work** shows what waits for this person. **Processes and tests** plays any standard purchase step by step.

| You work in | Start with | Look at |
| --- | --- | --- |
| Any department | Camille Laurent: create a request in your own words | Is the way to an order clear? |
| Management | Hugo Martin: approve one request, send one back | Do you have enough information to decide? |
| Purchasing | Marc Petit, test cases S15 and S30 | Offers, contracts, price differences |
| Accounting and tax | Claire Dubois, test cases S04, S16 and S33 | Several tax rates, exceptions, invoice next to its data |
| Internal audit | Nadia Fournier, **Audit and controls** | Change the log secretly and let the check find it |
| IT | [Technical specification](05-technical-specification.md), [Integrations](06-integrations.md), [Data model](03-data-model.md) | Operation, interfaces, security |

All cases with their expected results stand in [Test cases](09-test-cases.md).

## Good to know

- **Use invented data only.** No real invoices, names or bank accounts.
- **Demo clock:** the date in the prototype moves on with your steps, often by several days. After playing many cases, budgets are used up and contracts end. Then choose **Reset demo data**.
- **Simulated:** PSFT, KYRIBA, the supplier side and the e-invoicing platform. Nothing leaves your computer.
- **Tax rules are examples.** They show how the function works and are not confirmed tax advice. The final rules follow with the list of entities.
- **Not included:** real sign-in, e-mails and a supplier portal. The complete list stands in [Known limits](10-roadmap.md#known-limits-of-the-prototype).
- **Sign-in and speed cannot be judged here.** They belong to the target system.

## Report what you find

Note four things: the person you had chosen, the number of the purchase, what you expected and what happened. Say whether it is an error, a missing function or a question. Send it to the project lead of COMP, who collects the points. Please do not put internal information into GitHub, because the repository is public.
