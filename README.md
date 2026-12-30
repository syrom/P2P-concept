# P2P-concept

A self-hosted purchase-to-pay system for about 15,000 employees and 35 entities, next to PSFT and KYRIBA. This repository holds the concept, the specification and a working prototype.

![Technical setup](docs/diagrams/architecture.svg)

**Start with the [concept](docs/01-concept.md).** It explains the decisions and links to all other documents. For the decision on hosting: [IT setup](docs/12-it-setup.md) and [business case](docs/13-business-case.md). For make or buy: [comparison with SaaS providers](docs/14-business-case-buy-alternative.md).

## Start the prototype

For colleagues who evaluate the prototype: [Guide for evaluators](docs/11-evaluation-guide.md).

With Docker:

```
docker compose up --build
```

The image contains Tesseract for scanned invoices.

Or with Python 3.14 or later:

```
cd prototype
pip install -r requirements.txt
P2P_DEMO=1 python -m uvicorn app.main:app --port 8000
```

Use one worker only. The data belongs to one process, and one lock keeps the order of the event log. Several instances need PostgreSQL ([specification](docs/05-technical-specification.md)).

Scans also need Tesseract 5 with its languages, for example `apt-get install tesseract-ocr tesseract-ocr-fra tesseract-ocr-deu tesseract-ocr-spa`. Without it, an accountant types the values of a scan. PDFs with text work either way.

Then open http://localhost:8000. Choose a person at the top right. **Processes and tests** lists all test cases. The guide is in [Test cases](docs/09-test-cases.md).

With a real Flowable server as process engine:

```
docker compose -f compose.yaml -f compose.flowable.yaml up --build
```

The prototype has no sign-in. Run it on your own computer or in a protected network only, and use no real data.

| Setting | Effect |
| --- | --- |
| `P2P_DEMO` | `1` adds everything that exists only to show the prototype: test cases, reset, supplier side, secret change of the log. Without it these functions do not exist, and only master data is loaded. The compose file sets it |
| `P2P_ORIGINS` | Other addresses whose pages may call the API, separated by spaces. Default: none |
| `P2P_DB` | File for the data. Without it, everything is in memory and gone after a restart |
| `FLOWABLE_URL`, `FLOWABLE_USER`, `FLOWABLE_PASSWORD` | A Flowable server runs the processes. Without it, the prototype follows the BPMN files itself |
| `AI_BASE_URL`, `AI_MODEL`, `AI_API_KEY` | Connects a language model with an OpenAI-compatible interface. Without them, simple rules create the draft |

The interface is available in English and French. Choose the language at the top.

## Contents

| Folder | Content |
| --- | --- |
| `docs/` | Concept and specification |
| `db/` | Data model for PostgreSQL and DuckDB, additional controls for PostgreSQL |
| `processes/` | Processes (BPMN) and buying rule (DMN), with their generator |
| `prototype/` | Python service, web pages, tests |
| `tests/` | Tests on real PostgreSQL and Flowable |
| `tools/` | Generators for documents and the architecture diagram, calculation of the business case, list of all texts for the translation |
| `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md` | What changed, how to work here, how to report a weakness |

## Tests

```
cd prototype && pip install -r requirements-dev.txt && python -m pytest tests
```

The PostgreSQL and Flowable tests are described in [Test cases](docs/09-test-cases.md#automated-tests).

## Licence

All rights reserved, see [LICENSE](LICENSE). The repository is public to read. Parts of third parties keep their own licences ([list](prototype/static/vendor/LICENSES.txt)).
