# Contributing to Aftermath Studio

Thanks for your interest. The project is in early development and not yet open to outside contributions; this file describes how it will work once it is.

## Before you start

- Open an issue to discuss any change larger than a typo or a small fix. The design is documented in [`docs/`](docs/), and changes that contradict it need a conversation first.
- Read the [code of conduct](CODE_OF_CONDUCT.md).
- Never include API keys, personal data or content from your own universes in issues, pull requests or test fixtures.

## Contributor agreement

The project is licensed under the AGPL-3.0, and the maintainer may also offer it under a commercial license in the future. For that to be possible, contributors will be asked to sign a contributor license agreement (CLA) before their first pull request is merged. The agreement will be published here before the repository opens to contributions.

## Language

Code, comments, commit messages, issues and documentation are written in English. The tool itself is language-agnostic: each universe declares the language its stories are written in.

## Development setup

```bash
python -m venv .venv
. .venv/bin/activate          # on Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Copy `.env.example` to `.env` and fill in your own keys to run anything that calls an external API. Tests must not call external APIs; use the fakes in `tests/`.

## Pull requests

- One topic per pull request.
- Add or update tests for any behaviour you change.
- Update the documentation and the `CHANGELOG.md` when user-facing behaviour changes.
- Keep commits focused and write messages in the imperative mood ("Add canon query for knowledge by date").
