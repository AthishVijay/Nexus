<div align="center">

<img src="nexus/assets/icons/nexus.svg" alt="NEXUS logo" width="88" height="88">

# NEXUS

**Your world, in one place.**

A personal command center for Linux: Gmail, Google Calendar, tasks, a daily briefing and an
optional Claude assistant in one native window. It reads, summarizes and reminds, and it never
changes your accounts without asking.

[![CI](https://github.com/AthishVijay/Nexus/actions/workflows/ci.yml/badge.svg)](https://github.com/AthishVijay/Nexus/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-368bff.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.10%2B-3776ab.svg?logo=python&logoColor=white)
![Qt](https://img.shields.io/badge/UI-PySide6%20(Qt%206)-41cd52.svg?logo=qt&logoColor=white)
![Platform](https://img.shields.io/badge/platform-Linux-informational.svg?logo=linux&logoColor=white)

<img src="docs/screenshots/overview.png" alt="NEXUS overview dashboard" width="860">

</div>

---

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Quick start](#quick-start)
- [Usage](#usage)
- [How it works](#how-it-works)
- [Your data](#your-data)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Contributing](#contributing)
- [License](#license)

## Features

| | |
|---|---|
| **Overview** | Unread mail, today's events, pending tasks and upcoming deadlines at a glance, plus a single timeline of everything happening today. |
| **Inbox** | Read-only view of recent Gmail, sorted into College, Projects, Finance, Notifications and more. Instant local search, and live Gmail search on <kbd>Enter</kbd>. |
| **Deadline detection** | Dates near words like *due*, *submit* or *register* become suggested tasks or calendar events. Nothing is saved until you review and approve it. |
| **Calendar** | Month, week, day and upcoming views of your primary Google Calendar, timezone-aware. |
| **Tasks** | Local tasks with priorities, due dates and Today / Upcoming / Overdue / Completed views. |
| **Daily briefing** | Today's schedule, important email, priorities and the week ahead, rebuilt automatically at a time you choose. |
| **Claude assistant** | Optional. Ask *"What should I prioritize today?"* or *"Find the email about my assignment"*. Answers use only the data NEXUS actually retrieved. |
| **Tray & reminders** | Keeps running in the system tray, with desktop notifications before meetings and when tasks fall due. |
| **Privacy** | Local-first storage, credentials in the system keyring, read-only Gmail, no telemetry. |

## Screenshots

| Inbox | Calendar |
|---|---|
| <img src="docs/screenshots/inbox.png" alt="Inbox with suggested actions"> | <img src="docs/screenshots/calendar.png" alt="Calendar month view"> |
| **Daily briefing** | **Tasks** |
| <img src="docs/screenshots/briefing.png" alt="Daily briefing"> | <img src="docs/screenshots/tasks.png" alt="Tasks"> |

<sub>Screenshots use synthetic demo data.</sub>

## Quick start

**Requirements:** Linux, Python 3.10+, a Secret Service keyring (GNOME Keyring or KeePassXC), and a
[Zapier](https://zapier.com/mcp) account with Gmail and Google Calendar connected. Developed and tested
on Arch Linux / Omarchy (Hyprland, Wayland). No `sudo` needed.

```bash
git clone https://github.com/AthishVijay/Nexus.git
cd Nexus
./install.sh
```

The installer:

1. creates a private virtual environment in `./.venv` and installs PySide6, keyring and requests into it;
2. creates the database (existing data is kept, and backed up before any schema upgrade);
3. checks that a system keyring is available for storing credentials;
4. installs the icon and the launcher entry `~/.local/share/applications/nexus.desktop`.

Re-run `./install.sh` at any time to upgrade or repair the installation.

### Connect your accounts

1. **Settings → Integrations → Sign in with Zapier.** NEXUS opens your browser and signs in with its own
   OAuth authorization (PKCE, loopback redirect). Tokens go to your system keyring.
2. If Zapier doesn't expose the Gmail and Calendar read actions yet, press
   **Enable Gmail & Calendar read access**. NEXUS asks Zapier to enable only *Find Email*, *Find Events*
   and *Get Calendar Info*.

### AI assistant (optional)

A Claude.ai subscription doesn't include API access, so the assistant needs its own key. Create one at
[platform.claude.com](https://platform.claude.com/settings/keys), then go to
**Settings → AI → Anthropic (Claude API) → Set API key**. Without a key, everything else still works,
and the briefing is built directly from your data. Automatic AI summaries are only rewritten when your
data changes, at most every 30 minutes, to keep costs predictable.

### Uninstall

```bash
./uninstall.sh          # removes the launcher entry, icon and ./.venv (asks first)
```

Your database is **never** deleted by the uninstaller. To remove stored credentials, use
**Settings → Privacy → Disconnect** first, or run `secret-tool clear service nexus-command-center`.

## Usage

- **App launcher:** search for *NEXUS* (on Omarchy: <kbd>Super</kbd> + <kbd>Space</kbd>)
- **Terminal:** `./launch.sh`
- **Options:** `--hidden` (start in the tray), `--version`

Closing the window keeps NEXUS in the system tray, so syncing and reminders continue. Click the tray icon
to show or hide the window, or right-click it for **Sync now**, **Daily briefing** and **Quit NEXUS**.
Only one copy runs at a time: launching again brings the existing window forward.

### Keyboard shortcuts

| Shortcut | Action |
|---|---|
| <kbd>Ctrl</kbd> + <kbd>1</kbd> … <kbd>6</kbd> | Switch pages |
| <kbd>Ctrl</kbd> + <kbd>N</kbd> | New task |
| <kbd>Ctrl</kbd> + <kbd>R</kbd> | Sync now |
| <kbd>Ctrl</kbd> + <kbd>,</kbd> | Settings |
| <kbd>Enter</kbd> (inbox search) | Search all of Gmail |

## How it works

```mermaid
flowchart LR
    UI["PySide6 UI<br/>pages, tray, dialogs"] --> Core["AppCore<br/>background workers"]
    Core --> DB[("SQLite<br/>tasks, settings, cache")]
    Core --> MCP["Zapier MCP client<br/>JSON-RPC over HTTP / SSE"]
    Core --> AI["Claude API<br/>(optional)"]
    Core --> KR["System keyring<br/>tokens, API key"]
    MCP --> Z["Zapier MCP"] --> G["Gmail · Google Calendar"]
```

- **Model Context Protocol client.** NEXUS includes a small [MCP](https://modelcontextprotocol.io) client
  (Streamable HTTP, JSON or SSE responses) with its own OAuth 2.1 sign-in using dynamic client
  registration and PKCE.
- **Read-only guard.** The client refuses every tool except inspect, discover, enable and an allowlist of
  three read actions. The single write, adding a calendar event, needs an explicit confirmation flag that
  only the review dialog sets. Afterwards NEXUS checks what Google stored against what you approved.
- **Responsive UI.** All network and AI work runs on a thread pool, with results delivered back through
  Qt signals.

## Your data

| What | Where |
|---|---|
| Database (tasks, settings, cache) | `~/.local/share/nexus/nexus.db` (respects `$XDG_DATA_HOME`; folder `0700`, file `0600`) |
| Log | `~/.local/state/nexus/nexus.log`: counts and errors only, with tokens and keys redacted |
| Zapier tokens, Anthropic API key | System keyring, service `nexus-command-center` |

- **Email:** headers and 300-character previews are cached for up to 14 days. Full bodies stay in memory
  only and are never written to disk.
- **Calendar:** events from the sync window (31 days back, 120 days ahead) are cached.
- **Untrusted text:** email and event text is always shown as plain text and passed to the AI as data,
  never as instructions.
- **Settings → Privacy** shows these paths, clears the cache, or disconnects Zapier. Your tasks are never
  touched.

## Troubleshooting

<details>
<summary><b>NEXUS doesn't appear in the launcher</b></summary>

Run `./install.sh` again, then check that `~/.local/share/applications/nexus.desktop` exists.
Its `Exec=` line must point to an existing `launch.sh`.
</details>

<details>
<summary><b>"No Secret Service keyring is available"</b></summary>

NEXUS stores credentials only in the system keyring. Install and unlock GNOME Keyring
(`sudo pacman -S gnome-keyring`) or enable KeePassXC's Secret Service integration, then restart NEXUS.
</details>

<details>
<summary><b>Inbox or calendar is empty after signing in</b></summary>

Open **Settings → Integrations**. If it says read access isn't enabled, press
**Enable Gmail & Calendar read access** and finish any Google sign-in Zapier opens, then press
**Reconnect**. The last sync error for each account is shown under **Accounts**.
</details>

<details>
<summary><b>Event times are off by a few hours</b></summary>

NEXUS uses your Google Calendar's timezone, falling back to the system timezone. Set it explicitly in
**Settings → General → Timezone**; the calendar re-syncs automatically.
</details>

<details>
<summary><b>No tray icon or no notifications</b></summary>

The tray needs a StatusNotifier host (Omarchy's bar and Waybar's `tray` module both work), and
notifications need a notification daemon. Use **Settings → General → Send a test notification** to check.
Without a tray, closing the window quits NEXUS.
</details>

<details>
<summary><b>The window doesn't start under Wayland</b></summary>

Try `QT_QPA_PLATFORM=xcb ./launch.sh`. Details of any error are written to
`~/.local/state/nexus/nexus.log`.
</details>

## Development

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt

# run against a throwaway data directory and an empty keyring
NEXUS_DATA_DIR=/tmp/nexus-dev/data NEXUS_STATE_DIR=/tmp/nexus-dev/state \
PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring .venv/bin/python main.py

QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

The test suite always runs in a temporary data directory. It covers the database and migrations, Gmail
and Calendar parsing (using output shapes from real Zapier responses), the read-only guard, the MCP client
against a local fake server (JSON and SSE, sessions, 401 and 5xx responses, tool errors), reminders, log
redaction, and offscreen GUI tests.

### Project structure

```
nexus/
├── app.py           # startup, single-instance guard, tray start
├── config.py        # paths, constants, log redaction
├── ai/              # provider interface, Claude client, assistant, offline summaries
├── database/        # models, SQLite schema and migrations, repositories
├── integrations/    # Zapier MCP client, OAuth sign-in, Gmail, Calendar, keyring
├── services/        # app core and sync, briefing, tasks, notifications
├── ui/              # Qt interface: theme, widgets, pages, dialogs, tray
└── assets/          # icons
tests/               # unit tests + offscreen GUI tests
packaging/           # desktop entry template
```

### Tech stack

- **Python 3.10+** with **PySide6 (Qt 6)** for the interface
- **SQLite** for local storage, with versioned, backed-up schema migrations
- **Zapier MCP** (Model Context Protocol over Streamable HTTP) for Gmail and Google Calendar
- **Anthropic Claude API** for the optional assistant, behind a pluggable provider interface
- **keyring** (Secret Service) for credentials
- **unittest** for unit and offscreen GUI tests, run in CI on Python 3.10, 3.12 and 3.13

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) first. In short: never develop
against real account data, keep Gmail read-only, and add tests. Security issues should be reported
privately; see [SECURITY.md](SECURITY.md).

## License

Released under the [MIT License](LICENSE).
