"""Read the action items out of a postmortem, who owns them, and when they are due.

Postmortems are prose with a bullet list at the end. The list is the part that matters
and the part that rots, because nothing downstream knows the items exist.

Two shapes are accepted, because real documents use both:

* a section headed "Action items" / "Follow-ups" / "Next steps" / "TODO", whose bullets
  are the items, and
* checkboxes anywhere in the document, which survive being pasted into a ticket.

Nothing is inferred about ownership. An item with no owner is reported as unowned rather
than assigned to whoever wrote the document, since that assumption is how actions
silently transfer to nobody.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

SECTION_RE = re.compile(
    r"^#{1,6}\s*(?P<title>action items?|follow[- ]?ups?|next steps?|todos?|action list|"
    r"remediations?|preventative actions?|preventive actions?)\b.*$",
    re.IGNORECASE,
)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
CHECKBOX_RE = re.compile(r"^\s*[-*+]\s*\[(?P<mark>[ xX])\]\s*(?P<text>.+?)\s*$")
BULLET_RE = re.compile(r"^\s*[-*+]\s+(?P<text>.+?)\s*$")
MENTION_RE = re.compile(r"@(?P<handle>[A-Za-z0-9][A-Za-z0-9-]{0,38})")
#: Greedy by word, not by character: a non-greedy group with an optional closing paren
#: matches a single character and leaves "am)" behind for "sam" (a real bug here).
OWNER_RE = re.compile(
    r"\(?\s*owner:\s*(?P<named>[A-Za-z0-9][A-Za-z0-9._-]*(?:\s+[A-Za-z0-9][A-Za-z0-9._-]*){0,3})",
    re.IGNORECASE)
OWNER_TEXT_RE = re.compile(r"@[A-Za-z0-9][A-Za-z0-9-]{0,38}"
                           r"|\(?\s*owner:\s*[A-Za-z0-9][A-Za-z0-9._-]*"
                           r"(?:\s+[A-Za-z0-9][A-Za-z0-9._-]*){0,3}\s*\)?", re.IGNORECASE)
DUE_RE = re.compile(r"(?:due:?|by|deadline:?)\s*(?P<date>\d{4}-\d{2}-\d{2})", re.IGNORECASE)
DATE_RE = re.compile(r"(?P<date>\d{4}-\d{2}-\d{2})")

TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


@dataclass(frozen=True)
class Action:
    """One action item, with the fields the chase depends on."""

    text: str
    owner: Optional[str]
    due: Optional[str]
    line: int
    done: bool
    source: str
    signature: str

    @property
    def clean_text(self) -> str:
        """The text with owner and due metadata removed, for reading and for issues."""
        text = OWNER_TEXT_RE.sub("", self.text)
        text = DUE_RE.sub("", text)
        text = re.sub(r"\s{2,}", " ", text).strip(" -–—,;:")
        return text

    def to_dict(self) -> dict:
        return {
            "text": self.clean_text,
            "raw": self.text,
            "owner": self.owner,
            "due": self.due,
            "line": self.line,
            "done": self.done,
            "source": self.source,
            "signature": self.signature,
        }


def signature(text: str, *, take: int = 6) -> str:
    """A stable fingerprint for recurrence, not for identity.

    Owners and dates change between incidents; the action usually does not. Keeping the
    first six content tokens is deliberately lossy: "Add an alert for queue depth above
    500" and "add an alert for queue depth above 500 on web-2" must collapse to the same
    signature, because that repetition is the finding. At eight tokens they did not.
    """
    tokens = [t.lower() for t in TOKEN_RE.findall(text)]
    filler = {"a", "an", "the", "to", "for", "of", "and", "on", "in", "our", "this",
              "that", "we", "should", "must", "is", "be", "it", "with", "as"}
    meaningful = [t for t in tokens if t not in filler]
    return " ".join(meaningful[:take])


def _owner(text: str) -> Optional[str]:
    mention = MENTION_RE.search(text)
    if mention:
        return "@" + mention.group("handle")
    named = OWNER_RE.search(text)
    if not named:
        return None
    handle = named.group("named").strip().rstrip(".,;")
    return "@" + handle.lstrip("@") if handle else None


def _due(text: str) -> Optional[str]:
    match = DUE_RE.search(text)
    if match:
        return match.group("date")
    return None


def parse_text(text: str, source: str = "<pm>") -> List[Action]:
    """Every action item in one postmortem."""
    actions: List[Action] = []
    in_section = False
    section_level = 7

    for number, line in enumerate(text.splitlines(), start=1):
        heading = HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            if SECTION_RE.match(line):
                in_section, section_level = True, level
                continue
            if in_section and level <= section_level:
                in_section = False            # the action section ended
            continue

        body = None
        done = False
        checkbox = CHECKBOX_RE.match(line)
        if checkbox:
            body, done = checkbox.group("text"), checkbox.group("mark").lower() == "x"
        elif in_section:
            bullet = BULLET_RE.match(line)
            if bullet:
                body = bullet.group("text")
            elif line.strip() and not line.startswith((" ", "\t")):
                # prose inside the section is not an action
                continue

        if not body:
            continue
        item = body.strip()
        if len(item) < 4:
            continue
        actions.append(Action(
            text=item,
            owner=_owner(item),
            due=_due(item),
            line=number,
            done=done,
            source=source,
            signature=signature(item),
        ))
    return actions


def parse_file(path: Path) -> List[Action]:
    return parse_text(path.read_text(encoding="utf-8"), source=str(path))


def parse_paths(paths: Sequence[Path]) -> Tuple[List[Action], int]:
    """All actions from files or directories, plus how many documents were read."""
    actions: List[Action] = []
    documents = 0
    for path in paths:
        if path.is_dir():
            files = sorted(p for p in path.rglob("*.md") if p.is_file())
        else:
            files = [path]
        for f in files:
            try:
                found = parse_file(f)
            except (OSError, UnicodeDecodeError):
                continue
            documents += 1
            actions.extend(found)
    return actions, documents
