# Postmortem: checkout queue backlog

**Date:** 2026-10-14
**Duration:** 47 minutes of failed checkouts

## What happened

Workers saturated and the retry queue backed up until checkouts timed out.

## Action items

- [ ] Add an alert for queue depth above 500 @adaenonche92 due: 2026-10-21
- [ ] Add an alert for queue depth above 500 on web-2 @adaenonche92 due: 2026-10-28
- [x] Raise the worker count from 4 to 12 (owner: sam)
- [ ] Document the runbook for queue saturation
