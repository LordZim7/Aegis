"""Access modes and write-permission phrase detection.

safe / builder: read tools run freely, write tools need explicit
permission in the message. full_access: registered write tools may run.
"""

VALID_MODES = {"safe", "builder", "full_access"}

PERMISSION_PHRASES = [
    "--allow-write",
    "allow write",
    "you can write",
    "permission to write",
    "full permission",
    "you have my permission",
    "i give you permission",
    "go ahead and write",
]


def has_write_permission(text):
    lowered = text.lower()
    return any(phrase in lowered for phrase in PERMISSION_PHRASES)


def strip_permission_flags(text):
    cleaned = text

    for phrase in PERMISSION_PHRASES:
        cleaned = cleaned.replace(phrase, "")
        cleaned = cleaned.replace(phrase.upper(), "")
        cleaned = cleaned.replace(phrase.title(), "")

    return cleaned


def write_allowed(text, access_mode):
    return access_mode == "full_access" or has_write_permission(text)
