## Summary

<!-- What does this change and why? -->

## Checklist

- [ ] Tests pass: `QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests`
- [ ] New behaviour is covered by tests
- [ ] Tested only against a throwaway data directory (`NEXUS_DATA_DIR`), never real account data
- [ ] Gmail stays read-only; any new remote write needs explicit user confirmation
- [ ] README / CHANGELOG updated if user-facing
