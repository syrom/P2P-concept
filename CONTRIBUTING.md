# Contributing

The repository is public to read, all rights are reserved ([LICENSE](LICENSE)). Changes come from the owner and persons or tools the owner has asked.

1. Read [README.md](README.md) and [AGENTS.md](AGENTS.md).
2. Open or choose an issue.
3. Work on a feature branch, never on `main`.
4. Keep code, documents and tests in step. Generated files come from `python processes/build_processes.py` and `python tools/build_docs.py`.
5. Run the checks:

   ```
   pip install -r prototype/requirements-dev.txt -r prototype/requirements-check.txt
   ruff check . && ruff format --check . && mypy
   cd prototype && python -m pytest tests
   ```

6. Open a pull request. Only the owner approves and merges it.

`git config blame.ignoreRevsFile .git-blame-ignore-revs` hides the one commit that only changed the formatting.
