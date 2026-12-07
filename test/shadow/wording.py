"""What the case shadow tool's words are checked against (#6888): a word
naming a move, an issue number, and the seven hindsight mark icons."""

from __future__ import annotations

import re

#: A word naming a move; ``remove`` and a name such as ``move_label`` are none.
MOVE_WORD = re.compile(r"\bmov(e|es|ed|ing)\b", re.IGNORECASE)

#: An issue number, such as ``#6732``; a colour such as ``#440154`` has
#: more digits and is none.
ISSUE_NUMBER = re.compile(r"(?<![\w#])#\d{3,5}\b")

#: The icon of every hindsight mark a narrative line may carry.
MARK_ICONS = frozenset({"⭐", "👍", "⚠️", "➖", "👎", "🎲", "🔘"})
