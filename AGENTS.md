# Working rules for this repository

- `main` is protected by agreement: use feature branches and pull requests. The owner merges.
- Track outstanding work in GitHub Issues.
- Keep documents in step with the code. After changing `db/core.sql`, `processes/build_processes.py` or `prototype/app/scenarios.py` run:
  `python processes/build_processes.py && python tools/build_docs.py`
- Generated, do not edit by hand (a test compares them with a fresh build): `processes/*.bpmn`, `docs/diagrams/process-*.svg`, `docs/03-*.md`, `docs/04-*.md`, `docs/09-*.md`. Their texts are in `tools/build_docs.py` and `docs/parts/`.
- `docs/12-*.md` and `docs/13-*.md` are generated too: change `docs/parts/12-it-setup.md`, `13-business-case.md` or `13-inputs.csv`, then run `python tools/business_case.py && python tools/buy_case.py`. `docs/14-*.md` comes from `docs/parts/14-*` and both lists of inputs, through `python tools/buy_case.py`. Every input needs a source with a link or the word "Judgement".
- Every new process step needs a text in `STEPS` (`tools/build_docs.py`). Every scenario needs a requirement in `COVERAGE`.
- `db/core.sql` must run on PostgreSQL and DuckDB. PostgreSQL-only parts belong in `db/postgres_hardening.sql`.
- Business rules live in Python (`prototype/app/buying.py`, `contracts.py`, `engine.py`), not in process files or web pages.
- Every text on a screen, every message and every process label needs its French text in `prototype/static/fr.json` (key = English text, `{}` for values). Write one sentence as one text, do not glue parts together. `tests/test_french.py` names what is missing.
- Money is `Decimal`, never float. Every action writes an event with process and step.
- The event log holds no names, personnel numbers or typed texts. Use `self.pseudonym(person_id)` in details, messages of `Denied` and findings. A new detail that people type goes into `TYPED` (`buying.py`).
- COMP is an invented company. People, accounts and tax IDs are invented too. Do not add data of real companies or people.
- Do not write test counts or numbers of test cases into documents. They are out of date with the next change. Link to the test runs instead.
- Legal statements need an official source with a link and are confirmed by tax or legal.
- Automatic steps are methods `step_<node>`. They run in both modes, built-in and Flowable, and must not call the engine themselves; what follows from them goes through `self.flow`.
- A new table needs a line in section 6 of `db/postgres_hardening.sql`, or a place in the list of free tables in `tests/postgres/test_postgres.py`.
- The repository is public on purpose. The decisions and figures of COMP belong in `docs/10-roadmap.md`.
- Run before a pull request: `ruff check . && ruff format --check . && mypy` and `cd prototype && python -m pytest tests`. GitHub runs all suites.
- A new row rule in PostgreSQL needs its words in `tools/row_rules.py`. A new entry in `CHANGELOG.md` belongs to every pull request.
