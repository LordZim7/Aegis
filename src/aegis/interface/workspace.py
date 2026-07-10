"""Workspace grants — choosing the folder Aegis works in, safely.

A workspace is a user-granted directory that file tools operate inside.
The grant is deliberately narrow: it must be an existing directory, and it
may never be a filesystem-critical or top-level location. ToolContext
still enforces no-escape once a workspace is set; this module decides
whether a folder may become a workspace at all, and turns a natural phrase
("my documents") into a concrete path.
"""

from pathlib import Path


class WorkspaceError(ValueError):
    """A requested workspace folder can't be granted."""


# Natural names → their real location, resolved at call time (the home
# directory isn't known until runtime).
NAMED_FOLDERS = {
    "home": Path.home,
    "documents": lambda: Path.home() / "Documents",
    "my documents": lambda: Path.home() / "Documents",
    "downloads": lambda: Path.home() / "Downloads",
    "my downloads": lambda: Path.home() / "Downloads",
    "desktop": lambda: Path.home() / "Desktop",
}

_FORBIDDEN_NAMES = {
    "windows",
    "system32",
    "program files",
    "program files (x86)",
    "programdata",
}


def resolve_request(text):
    """Turn a user phrase or path into a candidate absolute path.

    Recognises a few natural folder names; otherwise treats the text as a
    filesystem path (expanding ``~``)."""
    cleaned = (text or "").strip().strip('"').strip("'")
    key = cleaned.lower()

    if key in NAMED_FOLDERS:
        return NAMED_FOLDERS[key]().resolve()

    return Path(cleaned).expanduser().resolve()


def validate(path):
    """Return a safe, resolved workspace directory, or raise
    WorkspaceError explaining why the folder can't be used."""
    resolved = Path(path).expanduser().resolve()

    if not resolved.exists() or not resolved.is_dir():
        raise WorkspaceError(
            f"That folder doesn't exist (or isn't a folder): {resolved}"
        )

    if _is_forbidden(resolved):
        raise WorkspaceError(
            f"I can't use {resolved} as a workspace — it's a system or "
            "top-level location. Point me at a specific project or "
            "documents folder instead."
        )

    return resolved


def _is_forbidden(path):
    # A drive root or filesystem root: C:\, D:\, /.
    if path == Path(path.anchor):
        return True

    # The home directory itself — subfolders (~/Documents) are fine.
    if path == Path.home():
        return True

    # Known system locations, by folder name.
    if path.name.lower() in _FORBIDDEN_NAMES:
        return True

    return False
