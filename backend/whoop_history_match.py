"""One-time CSV to WHOOP API identity matching, without persistence."""

from collections import defaultdict
from datetime import datetime, timedelta


def _offset_minutes(value):
    value = value.removeprefix("UTC")
    if value == "Z":
        return 0
    hours, minutes = map(int, value[1:].split(":"))
    return (hours * 60 + minutes) * (1 if value[0] == "+" else -1)


def match_history(api_rows, csv_rows, *, csv_offset_index, allow_csv_unmatched=False):
    """Return CSV-index→API-ID and extra IDs; reject missing or ambiguous CSV rows.

    A +1h match is allowed only when the CSV offset exceeds the API offset
    by one hour, as observed in the verified archive.
    """
    by_key = defaultdict(list)
    for index, row in enumerate(csv_rows):
        by_key[(row[0], row[1])].append(index)
    matched = {}
    extras = []
    seen_ids = set()
    for api in api_rows:
        api_id = api["api_id"]
        if api_id in seen_ids:
            raise ValueError("ID API WHOOP ripetuto")
        seen_ids.add(api_id)
        start = datetime.fromisoformat(api["start_local_api"]).replace(microsecond=0)
        end = datetime.fromisoformat(api["end_local_api"]).replace(microsecond=0)
        candidates = by_key.get((start, end), [])
        if not candidates:
            shifted = by_key.get((start + timedelta(hours=1), end + timedelta(hours=1)), [])
            candidates = [index for index in shifted if
                          _offset_minutes(csv_rows[index][csv_offset_index]) - _offset_minutes(api["api_offset"]) == 60]
        if len(candidates) > 1:
            raise ValueError("Abbinamento WHOOP ambiguo")
        if not candidates:
            extras.append(api_id)
            continue
        index = candidates[0]
        if index in matched:
            raise ValueError("Due ID API WHOOP per lo stesso record CSV")
        matched[index] = api_id
    if not allow_csv_unmatched and len(matched) != len(csv_rows):
        raise ValueError("Record CSV WHOOP senza ID API")
    return matched, extras
