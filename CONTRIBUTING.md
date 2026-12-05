# Contributing to NEXUS

Thanks for your interest in improving NEXUS! Bug reports, ideas and pull requests are all welcome.

## Getting started

```bash
git clone https://github.com/AthishVijay/Nexus.git
cd Nexus
python -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Run the app against a throwaway data directory and an empty keyring, so it never touches your
real accounts:

```bash
NEXUS_DATA_DIR=/tmp/nexus-dev/data NEXUS_STATE_DIR=/tmp/nexus-dev/state \
PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring \
.venv/bin/python main.py
```

## Ground rules

- **Never use real account data** while developing or testing. Use a scratch `NEXUS_DATA_DIR`, and
  never commit databases, logs, tokens, API keys or real emails. The test suite always runs in a
  temporary directory and refuses to start against the real database.
- **Read-only by default.** Gmail is never modified. Any new action that changes remote data must go
  through `ZapierMCPClient.write_action()`, be on its allowlist, and run only after the user confirms it
  in the UI.
- **Treat email and event text as untrusted.** Show it as plain text, and pass it to the AI as data,
  never as instructions.
- **Secrets live in the keyring.** Never write credentials to SQLite, config files or logs.
- **Keep the UI responsive.** Network and AI work runs in background workers, never on the GUI thread.

## Tests

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

The suite includes unit tests (`tests/test_core.py`) and offscreen GUI tests (`tests/test_ui.py`).
CI runs them on every push and pull request. Please add tests for new behaviour.

## Pull requests

1. Fork the repository and create a branch from `main`.
2. Make focused commits with clear messages.
3. Make sure the tests pass and update the README / CHANGELOG for user-facing changes.
4. Open a pull request describing what changed and why.
