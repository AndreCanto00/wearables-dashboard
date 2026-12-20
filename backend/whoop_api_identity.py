"""Pure WHOOP API identity merge for normalized, in-memory records.

No persistence or API calls. The caller must normalize and validate field values.
"""

COLLECTIONS = ("cycles", "recovery", "sleeps", "workouts")


def merge_by_api_id(current, incoming):
    """Return a new snapshot; an absent record in a window is not a deletion."""
    if set(current) != set(COLLECTIONS) or set(incoming) != set(COLLECTIONS):
        raise ValueError("Incomplete WHOOP collections")
    result = {kind: dict(current[kind]) for kind in COLLECTIONS}
    for kind in COLLECTIONS:
        seen = set()
        for row in incoming[kind]:
            identifier = row.get("api_id")
            if not isinstance(identifier, str) or not identifier:
                raise ValueError(f"Missing WHOOP API ID in {kind}")
            if identifier in seen:
                raise ValueError(f"Repeated WHOOP API ID in {kind}")
            seen.add(identifier)
            result[kind][identifier] = dict(row)
    return result
