"""Classify quota errors from structured provider records, never successful text."""

import json
import re


def quota_blocked(record):
    if not record.get("is_error") and record.get("subtype") in (None, "success"):
        return False
    blob = json.dumps(record, ensure_ascii=False)[:4000].lower()
    return bool(
        re.search(
            r"usage limit|rate.?limit|quota|insufficient_quota|too many requests|\b429\b|overloaded",
            blob,
        )
    )
