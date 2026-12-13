"""When the queue should start by itself: the next time a clock time comes round (#235). No Qt."""
from __future__ import annotations

from datetime import datetime, timedelta


def next_at(hour: int, minute: int, now: datetime | None = None) -> datetime:
    """The next time the clock shows hour:minute: today if that's still ahead, otherwise tomorrow."""
    now = now or datetime.now()
    at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if at <= now:
        at += timedelta(days=1)
    return at


def due(at: datetime | None, now: datetime | None = None) -> bool:
    """Has the start time come? (Also true when the computer slept through it.)"""
    return at is not None and (now or datetime.now()) >= at


def when_text(at: datetime, now: datetime | None = None) -> str:
    """"today at 22:30", "tomorrow at 06:00", or the date when it's further off."""
    now = now or datetime.now()
    clock = at.strftime("%H:%M")
    days = (at.date() - now.date()).days
    if days == 0:
        return f"today at {clock}"
    if days == 1:
        return f"tomorrow at {clock}"
    return f"{at.strftime('%Y-%m-%d')} at {clock}"
