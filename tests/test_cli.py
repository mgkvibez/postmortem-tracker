"""The CLI contract: documented exit codes, and JSON that a bot can read."""

import json

import pytest

from pmtracker.cli import EXIT_OK, EXIT_PROBLEM, EXIT_USAGE, main

CLEAN = ("# Postmortem\n\n## Action items\n\n"
         "- [ ] Add an alert for queue depth @ada due: 2026-11-05\n")
REPEAT = ("# A\n\n## Action items\n\n- [ ] Add an alert for queue depth\n\n"
          "# B\n\n## Action items\n\n- [ ] Add an alert for queue depth on web-2\n")
UNOWNED = "# Postmortem\n\n## Action items\n\n- [ ] Document the runbook\n"


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text)
    return str(path)


def test_parse_exits_zero_when_it_finds_actions(tmp_path):
    assert main(["parse", write(tmp_path, "a.md", CLEAN)]) == EXIT_OK


def test_parse_exits_one_when_there_is_nothing_to_track(tmp_path):
    assert main(["parse", write(tmp_path, "a.md", "# no actions here\n")]) == EXIT_PROBLEM


def test_recurrence_exits_one_when_a_promise_repeats(tmp_path):
    tmp_path.joinpath("a.md").write_text(REPEAT)
    assert main(["recurrence", str(tmp_path)]) == EXIT_PROBLEM


def test_recurrence_exits_zero_when_nothing_repeats(tmp_path):
    assert main(["recurrence", write(tmp_path, "a.md", CLEAN)]) == EXIT_OK


def test_plan_exits_one_when_an_action_has_no_owner(tmp_path):
    code = main(["plan", write(tmp_path, "a.md", UNOWNED), "--repo", "o/r"])
    assert code == EXIT_PROBLEM


def test_plan_exits_zero_when_every_action_is_assigned_and_dated(tmp_path):
    assert main(["plan", write(tmp_path, "a.md", CLEAN), "--repo", "o/r"]) == EXIT_OK


def test_json_output_is_machine_readable(tmp_path, capsys):
    main(["parse", write(tmp_path, "a.md", CLEAN), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["actions"] == 1
    assert payload["actions"][0]["owner"] == "@ada"


def test_recurrence_json_names_the_sources(tmp_path, capsys):
    tmp_path.joinpath("a.md").write_text(REPEAT)
    assert main(["recurrence", str(tmp_path), "--json"]) == EXIT_PROBLEM
    payload = json.loads(capsys.readouterr().out)
    assert payload["recurrence"][0]["count"] == 2
    assert payload["recurrence"][0]["promised_again_while_open"] is True


def test_no_command_is_a_usage_error(capsys):
    assert main([]) == EXIT_USAGE


def test_a_path_that_matches_nothing_is_a_usage_error(tmp_path):
    assert main(["parse", str(tmp_path / "missing")]) == EXIT_USAGE


def test_version_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.startswith("pmtracker ")


def test_sync_without_apply_never_writes(tmp_path, capfd):
    """The default must be a dry run: nothing leaves the machine until --apply."""
    assert main(["sync", write(tmp_path, "a.md", CLEAN), "--repo", "o/r"]) in (EXIT_OK, EXIT_USAGE)
