# Security

This repository holds a concept and a prototype. The prototype has no real sign-in, uses fictional data and must not be reachable from the internet. Its known limits are listed in [docs/10](docs/10-roadmap.md), the protection planned for the target system in [docs/05](docs/05-technical-specification.md).

## Report a weakness

Please do not open a public issue. Use **Security > Report a vulnerability** on GitHub. If the button is missing, ask the owner through the GitHub profile for a private way, without details. Describe the step to repeat it and the effect. Never send real invoices, bank accounts or personal data.

Only the current state of `main` is maintained.

## Checks

Every pull request runs a linter with security rules, a type check, a check of all Python packages for known weaknesses and a search for secrets in the whole history ([workflow](.github/workflows/tests.yml)). An accepted exception stands in the workflow with its reason.
