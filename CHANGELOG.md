# Changelog

## v0.1.0 - 2026-11-01

First release.

- Reads action items from two shapes real postmortems use: an "Action items" / "Follow-ups" /
  "Next steps" / "TODO" section, and checkboxes anywhere in the file.
- Extracts `@handle` and `(owner: name)` owners and `due:` / `by:` / `deadline:` dates. An item
  with no owner is reported `UNASSIGNED` rather than assigned to the document's author, because
  that inference is how actions transfer to nobody.
- `recurrence` groups the same action across postmortems and reports whether the promise is
  still open. Signatures merge on token prefix, so a qualified repeat ("...on web-2") counts.
- `sync` opens one GitHub issue per action, skipping anything already tracked via a hidden
  marker in the body. Dry run unless `--apply`. A repeated action inside the documents is
  marked `twice` and skipped instead of filing a duplicate.
- Zero runtime dependencies; `gh` only for `sync` and `plan --repo`. 26 tests.
