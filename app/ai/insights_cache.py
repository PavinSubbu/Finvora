"""Small per-user TTL cache for Phase 10D insights with commit invalidation."""

import builtins
import threading
import time

_CACHE = {}
_LOCK = threading.RLock()
_REGISTERED = False


def get(user_id, key):
    now = time.monotonic()
    with _LOCK:
        entry = _CACHE.get((int(user_id), key))
        if not entry:
            return None
        expires_at, value = entry
        if expires_at <= now:
            _CACHE.pop((int(user_id), key), None)
            return None
        return value


def set(user_id, key, value, ttl_seconds=45):
    with _LOCK:
        _CACHE[(int(user_id), key)] = (time.monotonic() + ttl_seconds, value)
    return value


def invalidate_user(user_id):
    if user_id is None:
        return
    uid = int(user_id)
    with _LOCK:
        keys = [key for key in _CACHE if key[0] == uid]
        for key in keys:
            _CACHE.pop(key, None)


def clear():
    with _LOCK:
        _CACHE.clear()


def size():
    with _LOCK:
        return len(_CACHE)


def get_or_compute(user_id, key, loader, ttl_seconds=45, force=False):
    if not force:
        cached = get(user_id, key)
        if cached is not None:
            return cached
    value = loader()
    set(user_id, key, value, ttl_seconds=ttl_seconds)
    return value


def register_cache_invalidation():
    """Invalidate cached insights for affected users after committed writes."""

    global _REGISTERED
    if _REGISTERED:
        return
    from sqlalchemy import event, inspect as sa_inspect
    from sqlalchemy.orm import Session

    @event.listens_for(Session, "before_commit")
    def _capture_users(session):
        affected = builtins.set(
            session.info.get("_insights_affected_users") or builtins.set()
        )
        try:
            objects = list(session.new) + list(session.dirty) + list(session.deleted)
        except Exception:
            objects = []
        for obj in objects:
            try:
                state = sa_inspect(obj)
                obj_dict = state.dict
            except Exception:
                obj_dict = None
                state = None
            uid = obj_dict.get("user_id") if obj_dict is not None else None
            if uid is not None:
                affected.add(int(uid))
                continue
            if type(obj).__name__ == "User":
                obj_id = obj_dict.get("id") if obj_dict is not None else None
                if obj_id is None and state is not None and state.identity:
                    obj_id = state.identity[0]
                if obj_id is not None:
                    affected.add(int(obj_id))
        session.info["_insights_affected_users"] = affected

    @event.listens_for(Session, "after_commit")
    def _invalidate_users(session):
        affected = session.info.pop("_insights_affected_users", builtins.set())
        if affected:
            for uid in affected:
                invalidate_user(uid)

    @event.listens_for(Session, "after_rollback")
    def _clear_pending(session):
        session.info.pop("_insights_affected_users", None)

    _REGISTERED = True
