"""Secure one-time server-session queue for Finvora Living Orb UI events.

Events are stored strictly inside Flask's signed session cookie (never in URLs
or localStorage) and contain only non-sensitive reaction metadata (event type,
unique ID, generic UI label, and relative progress percentages). Each event is
consumed exactly once on the next rendered HTML page that loads the Orb
controller so redirects animate once and never repeat on reload.
"""

import uuid
from flask import session

SESSION_KEY = "fv_orb_events"
MAX_PENDING_EVENTS = 6

ALLOWED_EVENT_TYPES = {
    "finvora:income-added",
    "finvora:expense-added",
    "finvora:savings-contributed",
    "finvora:goal-completed",
    "finvora:budget-warning",
    "finvora:financial-data-updated",
}


def queue_orb_event(event_type, label="", **meta):
    """Queue a validated UI reaction event after a confirmed DB commit."""
    if event_type not in ALLOWED_EVENT_TYPES:
        return None
    event = {
        "id": uuid.uuid4().hex[:16],
        "type": event_type,
        "label": str(label or "")[:80],
    }
    for key in ("prevPct", "nextPct", "fillRatio", "level", "goalName"):
        if key in meta and meta[key] is not None:
            val = meta[key]
            if isinstance(val, (int, float)):
                event[key] = round(float(val), 2)
            elif key in ("level", "goalName"):
                event[key] = str(val)[:60]
    pending = list(session.get(SESSION_KEY) or [])
    pending.append(event)
    if len(pending) > MAX_PENDING_EVENTS:
        pending = pending[-MAX_PENDING_EVENTS:]
    session[SESSION_KEY] = pending
    session.modified = True
    return event


def consume_orb_events():
    """Atomically read and clear pending Orb UI events for this session."""
    events = session.pop(SESSION_KEY, None)
    if not events:
        return []
    session.modified = True
    return [ev for ev in events if isinstance(ev, dict) and ev.get("type") in ALLOWED_EVENT_TYPES]
