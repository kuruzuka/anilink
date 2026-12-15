"""
Audit log (file handling).

Every important action is appended as one line to logs/audit.log:

    2026-11-10 15:30:02 | encoder | HARVEST_CREATED | #12 M-0001 RICE A 120.00 kg

The file is opened in append mode ("a") so old lines are never erased.
"""

import logging
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

# Tuple: the fixed order of the fields in each log line.
AUDIT_FIELDS = ("time", "user", "action", "detail")
SEPARATOR = " | "


def _clean(text):
    """Keep each entry on one line and keep the separator unambiguous."""
    return str(text).replace("\n", " ").replace("\r", " ").replace("|", "/")


def log_action(user, action, detail=""):
    """Append one action to the audit log. Never stops the program on failure."""
    if user is not None and getattr(user, "is_authenticated", False):
        username = user.get_username()
    elif isinstance(user, str) and user:
        username = user
    else:
        username = "anonymous"

    timestamp = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S")
    line = SEPARATOR.join((timestamp, _clean(username), _clean(action), _clean(detail)))

    path = Path(settings.AUDIT_LOG_FILE)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as log_file:
            log_file.write(line + "\n")
    except OSError as error:
        # A logging failure must not crash the page the user is using.
        logger.warning("Could not write to the audit log: %s", error)


def read_recent(limit=50):
    """Return the newest `limit` entries as a list of dictionaries (newest first)."""
    path = Path(settings.AUDIT_LOG_FILE)
    try:
        with open(path, "r", encoding="utf-8") as log_file:
            lines = log_file.readlines()
    except FileNotFoundError:
        return []  # no actions have been logged yet

    entries = []
    for line in reversed(lines[-limit:]):
        parts = line.rstrip("\n").split(SEPARATOR, 3)
        if len(parts) == len(AUDIT_FIELDS):
            entries.append(dict(zip(AUDIT_FIELDS, parts)))
        elif line.strip():
            # A damaged line is shown as-is instead of crashing the page.
            entries.append({"time": "", "user": "", "action": "UNREADABLE", "detail": line.strip()})
    return entries
