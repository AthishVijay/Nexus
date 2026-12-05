# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-06

### Added

- Overview dashboard with unread mail, today's events, pending tasks, upcoming deadlines and a unified timeline.
- Read-only Gmail inbox with automatic categories, local search and live Gmail search.
- Google Calendar month, week, day and upcoming views, timezone-aware.
- Local tasks with priorities, due dates and Today / Upcoming / Overdue / Completed views.
- Deadline detection in email, with suggested tasks and calendar events that are saved only after approval.
- Daily briefing, rebuilt automatically at a chosen time.
- Optional Claude assistant grounded only in retrieved data, plus AI email summaries.
- Zapier MCP client with its own OAuth 2.1 (PKCE) sign-in and a read-only allowlist; adding a calendar
  event is the single write and needs explicit confirmation.
- System tray mode, single-instance launching and desktop reminders for meetings and tasks.
- Local-first SQLite storage with backed-up migrations; credentials kept in the system keyring.
- Per-user installer and uninstaller with desktop launcher integration.

[1.0.0]: https://github.com/AthishVijay/Nexus/releases/tag/v1.0.0
