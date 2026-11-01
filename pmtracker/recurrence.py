"""The finding nobody has: the same action promised after every incident.

One postmortem's action list is a to-do list. The same action in four postmortems is a
process problem, and it stays invisible while the documents are read one at a time.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import List, Optional

from .parse import Action


@dataclass
class Recurrence:
    signature: str
    actions: List[Action] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.actions)

    @property
    def sources(self) -> List[str]:
        seen, out = set(), []
        for action in self.actions:
            if action.source not in seen:
                seen.add(action.source)
                out.append(action.source)
        return out

    @property
    def example(self) -> str:
        return self.actions[0].clean_text

    @property
    def all_done(self) -> bool:
        return all(a.done for a in self.actions)

    @property
    def promised_again_while_open(self) -> bool:
        """Promised more than once and not finished: the chase never happened."""
        return self.count > 1 and not self.all_done

    def to_dict(self) -> dict:
        return {
            "signature": self.signature,
            "count": self.count,
            "sources": self.sources,
            "example": self.example,
            "all_done": self.all_done,
            "promised_again_while_open": self.promised_again_while_open,
            "owners": sorted({a.owner for a in self.actions if a.owner}),
        }


def _is_prefix(short: str, long: str) -> bool:
    return long.startswith(short) and (short == long or long[len(short)] == " ")


def find_recurrence(actions: Sequence[Action], *, min_count: int = 2) -> List[Recurrence]:
    """Group actions into repeats, most repeated first.

    Signatures are merged when one is a token prefix of the other, because the same action
    gets qualified differently each time: "add an alert for queue depth" is the same
    promise as "add an alert for queue depth on web-2", and requiring exact equality hid
    exactly the repetition this command exists to report.
    """
    groups = {}
    for action in actions:
        if not action.signature:
            continue
        groups.setdefault(action.signature, Recurrence(action.signature)).actions.append(action)

    merged = {}
    for key in sorted(groups, key=lambda s: (len(s.split()), s)):
        parent = next((k for k in merged if _is_prefix(k, key)), None)
        if parent is None:
            merged[key] = groups[key]
        else:
            merged[parent].actions.extend(groups[key].actions)

    found = [r for r in merged.values() if r.count >= min_count]
    return sorted(found, key=lambda r: (-r.count, r.signature))


def overdue(actions: Sequence[Action], today: Optional[dt.date] = None) -> List[Action]:
    """Actions whose due date has passed while still unchecked."""
    today = today or dt.date.today()
    late = []
    for action in actions:
        if action.done or not action.due:
            continue
        try:
            due = dt.date.fromisoformat(action.due)
        except ValueError:
            continue
        if due < today:
            late.append(action)
    return late


def unassigned(actions: Sequence[Action]) -> List[Action]:
    """Actions with no owner. This is the mechanism by which they vanish."""
    return [a for a in actions if not a.owner and not a.done]


def undated(actions: Sequence[Action]) -> List[Action]:
    """Actions with no due date: nothing ever makes them urgent."""
    return [a for a in actions if not a.due and not a.done]
