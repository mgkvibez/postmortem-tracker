"""The command line. I/O lives here; parsing and grouping stay pure."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .issues import plan as plan_issues
from .issues import run_gh
from .issues import sync as sync_issues
from .parse import Action, parse_paths
from .recurrence import (
    find_recurrence,
    overdue,
    unassigned,
    undated,
)

EXIT_OK = 0
EXIT_PROBLEM = 1
EXIT_USAGE = 2


def _load(paths: List[str]) -> tuple[List[Action], int]:
    return parse_paths([Path(p) for p in paths])


def _summary(actions: List[Action]) -> dict:
    return {
        "actions": len(actions),
        "done": sum(1 for a in actions if a.done),
        "unassigned": len(unassigned(actions)),
        "undated": len(undated(actions)),
        "overdue": len(overdue(actions)),
    }


def _cmd_parse(actions: List[Action], as_json: bool) -> int:
    if as_json:
        print(json.dumps({"actions": [a.to_dict() for a in actions],
                          "summary": _summary(actions)}, indent=2))
    else:
        if not actions:
            print("no action items found")
            return EXIT_PROBLEM
        for action in actions:
            mark = "x" if action.done else " "
            owner = action.owner or "UNASSIGNED"
            due = action.due or "no date"
            print("  [%s] %-58s %-16s %s" % (mark, action.clean_text[:58], owner, due))
    return EXIT_OK


def _cmd_plan(actions: List[Action], repo: str, as_json: bool, runner=None) -> int:
    items = plan_issues(actions, repo, runner)
    if as_json:
        print(json.dumps({"repo": repo, "issues": [i.to_dict() for i in items],
                          "summary": _summary(actions)}, indent=2))
    else:
        for item in items:
            state = "tracked" if item.exists else ("twice" if item.duplicate else "create")
            print("  %-7s %-58s %s" % (state, item.title[:58], item.action.owner or "UNASSIGNED"))
        missing = _summary(actions)["unassigned"]
        if missing:
            print("\n%d action(s) have no owner. That is how they vanish." % missing)
    risky = unassigned(actions) or undated(actions)
    return EXIT_PROBLEM if risky else EXIT_OK


def _cmd_sync(actions: List[Action], repo: str, apply: bool, as_json: bool) -> int:
    result = sync_issues(actions, repo, apply=apply)
    if as_json:
        print(json.dumps({
            "repo": repo, "applied": result.applied,
            "created": result.created, "skipped": result.skipped,
            "failed": result.failed,
        }, indent=2))
    else:
        if not result.applied:
            todo = [i for i in result.planned if not i.exists and not i.duplicate]
            print("dry run: %d issue(s) would be created, %d already tracked"
                  % (len(todo), len(result.skipped)))
            for item in todo:
                print("  + %s" % item.title[:66])
            if todo:
                print("\nre-run with --apply to create them")
            return EXIT_OK
        print("created %d, skipped %d, failed %d"
              % (len(result.created), len(result.skipped), len(result.failed)))
        for line in result.failed:
            print("  failed: %s" % line)
    return EXIT_PROBLEM if result.failed else EXIT_OK


def _cmd_recurrence(actions: List[Action], min_count: int, as_json: bool) -> int:
    groups = find_recurrence(actions, min_count=min_count)
    if as_json:
        print(json.dumps({"recurrence": [g.to_dict() for g in groups],
                          "summary": _summary(actions)}, indent=2))
        return EXIT_PROBLEM if any(g.promised_again_while_open for g in groups) else EXIT_OK
    if not groups:
        print("no action repeats across %d postmortem(s)" % len(actions))
        return EXIT_OK
    for group in groups:
        flag = "STILL OPEN" if group.promised_again_while_open else "done"
        print("  %dx  %-8s %s" % (group.count, flag, group.example[:62]))
        print("       promised in: %s" % ", ".join(group.sources))
    return EXIT_PROBLEM if any(g.promised_again_while_open for g in groups) else EXIT_OK


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pmtracker",
        description="Parse the action items out of postmortems and track them to done.",
        epilog="Exit 0 clean, 1 something needs attention, 2 usage or gh failure.")
    parser.add_argument("--version", action="version", version="pmtracker %s" % __version__)
    sub = parser.add_subparsers(dest="command")

    for name, help_text in (("parse", "list the action items found"),
                            ("plan", "show the issues that would be created"),
                            ("sync", "create the missing issues"),
                            ("recurrence", "find actions promised in more than one postmortem")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("paths", nargs="+")
        p.add_argument("--json", action="store_true")
        if name in ("plan", "sync"):
            p.add_argument("--repo", required=True, help="OWNER/NAME")
        if name == "sync":
            p.add_argument("--apply", action="store_true",
                           help="actually create them; without this nothing is written")
        if name == "recurrence":
            p.add_argument("--min-count", type=int, default=2)

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return EXIT_USAGE

    actions, files = _load(args.paths)
    if files == 0:
        print("no postmortems matched the given paths", file=sys.stderr)
        return EXIT_USAGE

    if args.command == "parse":
        return _cmd_parse(actions, args.json)
    if args.command == "plan":
        return _cmd_plan(actions, args.repo, args.json)
    if args.command == "sync":
        if run_gh(["issue", "list", "--repo", args.repo, "--limit", "1"])[0] != 0:
            print("gh is not available or not authenticated for %s" % args.repo, file=sys.stderr)
            return EXIT_USAGE
        return _cmd_sync(actions, args.repo, args.apply, args.json)
    return _cmd_recurrence(actions, args.min_count, args.json)


if __name__ == "__main__":
    raise SystemExit(main())
