# Security Policy

NEXUS reads your Gmail and Google Calendar through Zapier MCP and stores tasks, settings and a short
email/calendar cache locally in SQLite. OAuth tokens and the optional Anthropic API key are kept only
in the system keyring. Gmail access is read-only; the only remote change NEXUS can make is adding a
calendar event after you confirm it.

## Reporting a vulnerability

If you find a security or privacy issue (for example, a way for a crafted email to trigger an
unapproved action, leak a token into logs, or bypass the read-only guard), please **do not open a
public issue**. Instead, report it privately through GitHub's
[private vulnerability reporting](https://github.com/AthishVijay/Nexus/security/advisories/new).

Please include steps to reproduce and the NEXUS version (`./launch.sh --version`). Never include your
database, emails, tokens or API keys in a report.
