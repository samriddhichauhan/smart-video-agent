"""Flashcard scheduling: a Leitner system. The better a card is known, the longer until it returns."""

from __future__ import annotations

from datetime import datetime, timedelta

RATINGS = ("again", "good", "easy")
INTERVALS = (timedelta(minutes=10), timedelta(days=1), timedelta(days=3),
             timedelta(days=7), timedelta(days=14), timedelta(days=30))
MAX_BOX = len(INTERVALS) - 1
MASTERED_BOX = 4  # remembered well enough to wait two weeks


def schedule(box: int, due_at: datetime, rating: str, now: datetime) -> tuple[int, datetime]:
    """The card's next box and due time."""
    if rating not in RATINGS:
        raise ValueError(f"Unknown rating: {rating}")
    if rating == "again":
        return 0, now + INTERVALS[0]
    if box > 0 and due_at > now:
        return box, due_at  # practising early proves little, so it doesn't push the card back
    box = min(box + (2 if rating == "easy" else 1), MAX_BOX)
    return box, now + INTERVALS[box]
