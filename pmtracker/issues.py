"""Turn actions into issues, once, and never twice.

Creating issues is a write to someone else's repository, so two rules apply. The default
is a dry run: ``--apply`` is required to touch anything. And every issue carries a marker
built from the action's signature, so re-running after a new postmortem is added does not
produce a second copy of an issue that already exists.

The ``gh`` CLI is called through ``subprocess`` rather than the REST API on purpose: it
already holds the user's credentials, so this tool never needs a token of its own.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .parse import Action

Marker = str

#: ``runner(argv) -> (returncode, stdout)``. Injectable so tests never shell out.
Runner = Callable[[Sequence[str]], "tuple[int, str]"]


def marker_for(action: Action) -> str:
    return "<!-- pmtracker:%s -->" % action.signature


def issue_title(action: Action) -> str:
    """The action, prefixed so the issue reads correctly in a list."""
    text = action.clean_text
    return text[:120] if text else "(action item with no text)"


def issue_body(action: Action) -> str:
    lines = [
        "Action item carried over from a postmortem.",
        "",
        "> %s" % action.clean_text,
        "",
    ]
    if action.owner:
        lines.append("- **Owner:** %s" % action.owner)
    else:
        lines.append("- **Owner:** _unassigned_ (the reason actions vanish)")
    if action.due:
        lines.append("- **Due:** %s" % action.due)
    lines += ["- **Source:** `%s` line %d" % (action.source, action.line), "", marker_for(action)]
    return "\n".join(lines)


@dataclass
class PlannedIssue:
    action: Action
    title: str
    body: str
    exists: bool = False       # already tracked as an issue in the repo
    duplicate: bool = False    # the same action written twice in the documents

    def to_dict(self) -> dict:
        return {"title": self.title, "owner": self.action.owner,
                "due": self.action.due, "exists": self.exists,
                "duplicate": self.duplicate,
                "signature": self.action.signature}


@dataclass
class SyncResult:
    planned: List[PlannedIssue] = field(default_factory=list)
    created: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    failed: List[str] = field(default_factory=list)
    applied: bool = False


def run_gh(argv: Sequence[str], *, timeout: int = 120) -> tuple[int, str]:
    """The real runner. Returns (returncode, stdout), never raises for a missing gh."""
    try:
        done = subprocess.run(
            ["gh", *argv], capture_output=True, text=True, timeout=timeout, check=False,
        )
    except FileNotFoundError:
        return 127, "gh: command not found. Install the GitHub CLI, or run with --dry-run."
    except subprocess.TimeoutExpired:
        return 124, "gh: timed out after %ds" % timeout
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def existing_signatures(repo: str, runner: Runner) -> set:
    """Signatures already present as issues, open or closed."""
    code, out = runner(["issue", "list", "--repo", repo, "--state", "all",
                        "--limit", "500", "--json", "body"])
    if code != 0:
        return set()
    found = set()
    for line in out.splitlines():
        line = line.strip()
        if not line or not line.startswith("["):
            continue
        for marker in _markers_in(line):
            found.add(marker)
    return found


def _markers_in(text: str) -> List[str]:
    markers: List[str] = []
    index = text.find("<!-- pmtracker:")
    while index != -1:
        end = text.find("-->", index)
        if end == -1:
            break
        markers.append(text[index + len("<!-- pmtracker:"):end].strip())
        index = text.find("<!-- pmtracker:", end)
    return markers


def plan(actions: Sequence[Action], repo: str,
         runner: Optional[Runner] = None) -> List[PlannedIssue]:
    """What would be created, without creating anything."""
    already = existing_signatures(repo, runner) if runner else set()
    seen: Dict[str, bool] = {}
    planned: List[PlannedIssue] = []
    for action in actions:
        duplicate_in_batch = action.signature in seen
        planned.append(PlannedIssue(
            action=action,
            title=issue_title(action),
            body=issue_body(action),
            exists=action.signature in already,
            duplicate=duplicate_in_batch,
        ))
        seen[action.signature] = True
    return planned


def sync(actions: Sequence[Action], repo: str, *, apply: bool = False,
         runner: Optional[Runner] = None) -> SyncResult:
    """Create the missing issues. Dry run unless ``apply`` is true."""
    run = runner or run_gh
    result = SyncResult(applied=apply)
    result.planned = plan(actions, repo, run)

    for item in result.planned:
        if item.exists or item.duplicate:
            result.skipped.append(item.action.signature)
            continue
        if not apply:
            continue
        argv = ["issue", "create", "--repo", repo, "--title", item.title,
                "--body", item.body]
        if item.action.owner:
            argv += ["--assignee", item.action.owner.lstrip("@")]
        code, out = run(argv)
        if code == 0:
            result.created.append(out.strip().splitlines()[-1] if out.strip() else item.title)
        else:
            result.failed.append("%s (%s)" % (item.action.signature, out.strip()[:120]))
    return result
