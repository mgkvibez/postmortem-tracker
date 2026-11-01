"""Parsing, recurrence, and the issue planning that must not duplicate anything."""

import datetime as dt
from pathlib import Path

from pmtracker.issues import marker_for, plan, sync
from pmtracker.parse import parse_text, signature
from pmtracker.recurrence import find_recurrence, overdue, unassigned

DOC = """# Postmortem

## Action items

- [ ] Add an alert for queue depth @ada due: 2026-10-21
- [x] Raise the worker count (owner: sam)
- [ ] Document the runbook
"""


def test_both_shapes_are_read_section_and_bare_checkbox():
    section = parse_text(DOC, "inc.md")
    bare = parse_text("- [ ] Ship the fix\n", "inc.md")
    assert len(section) == 3
    assert len(bare) == 1


def test_owner_forms_parse_fully():
    actions = parse_text(DOC, "inc.md")
    assert actions[0].owner == "@ada"
    # regression: a non-greedy group matched one character and left "am)" behind
    assert actions[1].owner == "@sam"
    assert "am)" not in actions[1].clean_text


def test_an_unowned_action_is_reported_unowned_not_guessed():
    actions = parse_text(DOC, "inc.md")
    assert actions[2].owner is None
    assert [a.clean_text for a in unassigned(actions)] == ["Document the runbook"]


def test_due_date_and_done_state():
    actions = parse_text(DOC, "inc.md")
    assert actions[0].due == "2026-10-21"
    assert [a.done for a in actions] == [False, True, False]


def test_overdue_only_counts_undone_past_dates():
    past = dt.date(2026, 11, 1)
    actions = parse_text(DOC, "inc.md")
    assert [a.clean_text for a in overdue(actions, today=past)] == ["Add an alert for queue depth"]


def test_signature_collapses_the_same_action_across_incidents():
    a = signature("Add an alert for queue depth above 500")
    b = signature("add an alert for queue depth above 500 on web-2")
    assert a == b
    assert signature("Document the runbook") != a


def test_recurrence_reports_repeats_and_whether_they_still_stand():
    acts = parse_text("- [ ] Add an alert for queue depth\n", "a.md")
    acts += parse_text("- [ ] Add an alert for queue depth on web-2\n", "b.md")
    groups = find_recurrence(acts)
    assert len(groups) == 1
    assert groups[0].count == 2
    assert groups[0].promised_again_while_open is True
    assert groups[0].sources == ["a.md", "b.md"]


def test_recurrence_needs_a_real_repeat():
    acts = parse_text("- [ ] Add an alert for queue depth\n- [ ] Rotate the signing key\n", "a.md")
    assert find_recurrence(acts) == []


def test_one_action_plans_one_issue_and_a_repeat_is_flagged_not_duplicated():
    acts = parse_text(DOC, "inc.md")
    planned = plan(acts, "owner/repo", runner=None)
    assert [p.duplicate for p in planned] == [False, False, False]
    assert planned[0].exists is False

    twice = parse_text("- [ ] Add an alert for queue depth\n"
                       "- [ ] Add an alert for queue depth\n", "a.md")
    planned2 = plan(twice, "owner/repo", runner=None)
    assert planned2[0].duplicate is False
    assert planned2[1].duplicate is True


def test_an_already_tracked_issue_is_skipped_not_recreated():
    acts = parse_text("- [ ] Add an alert for queue depth\n", "a.md")
    marker = marker_for(acts[0])

    def runner(argv):
        if "list" in argv:
            return 0, '[{"number": 7, "body": "text %s"}]' % marker
        raise AssertionError("must not create: %s" % argv)

    result = sync(acts, "owner/repo", apply=True, runner=runner)
    assert result.created == []
    assert result.skipped == [acts[0].signature]


def test_sync_without_apply_writes_nothing():
    acts = parse_text("- [ ] Add an alert for queue depth\n", "a.md")
    calls = []

    def runner(argv):
        calls.append(argv)
        return (0, "[]") if "list" in argv else (0, "https://example/1")

    result = sync(acts, "owner/repo", apply=False, runner=runner)
    assert result.applied is False
    assert result.created == []
    assert not any("create" in c for c in calls)


def test_the_issue_body_carries_the_marker_so_reruns_are_idempotent():
    acts = parse_text(DOC, "inc.md")
    body = plan(acts, "owner/repo")[0].body
    assert marker_for(acts[0]) in body
    assert "inc.md" in body


def test_a_failed_create_is_reported_not_swallowed():
    acts = parse_text("- [ ] Add an alert for queue depth\n", "a.md")

    def runner(argv):
        return (0, "[]") if "list" in argv else (1, "gh: not authorised")

    result = sync(acts, "owner/repo", apply=True, runner=runner)
    assert result.created == []
    assert len(result.failed) == 1


def test_files_are_read_from_a_directory(tmp_path):
    from pmtracker.parse import parse_paths
    (tmp_path / "one.md").write_text(DOC)
    (tmp_path / "two.md").write_text("- [ ] Add an alert for queue depth\n")
    acts, files = parse_paths([Path(tmp_path)])
    assert files == 2
    assert len(acts) == 4
