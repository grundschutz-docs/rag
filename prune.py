"""Which points of a collection are left over from an earlier export.

Standard library only, so the rule that decides what gets deleted is tested without installing anything.
"""
import uuid

# Fixed once, used for every point ID this project ever creates -- not meant
# to match any other project's namespace, just needs to stay constant here.
NAMESPACE = uuid.UUID("9b6c3a1e-2f8d-4b7a-9e3c-1a5f7d2b6e40")

# Above this share of the records in the file, nothing is deleted without --force-prune.
MAX_STALE_SHARE = 0.1


def point_id_for(control_id: str) -> str:
    return str(uuid.uuid5(NAMESPACE, control_id))


def stale_point_ids(points, current_ids) -> list:
    """IDs of the points that index.py created for a control which is no longer in the file.

    `points` yields (point_id, payload). A point counts as ours only if its ID is the one derived
    from the control ID in its payload, so points that something else wrote into the same
    collection are never selected.
    """
    stale = []
    for point_id, payload in points:
        control_id = (payload or {}).get("id")
        if not isinstance(control_id, str) or control_id in current_ids:
            continue
        if str(point_id) == point_id_for(control_id):
            stale.append(point_id)
    return stale


def too_many(stale_count: int, record_count: int) -> bool:
    """True if so much would go that a cut-off or filtered file is the likelier explanation."""
    return stale_count > record_count * MAX_STALE_SHARE
