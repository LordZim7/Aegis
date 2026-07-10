"""File tools: list, read, find, search, write, append, replace. All
paths go through the ToolContext sandbox."""

import fnmatch

from aegis.tools.base import Tool, ToolParam, ToolResult
from aegis.tools.registry import register_tool

EXCLUDED_DIRECTORIES = {
    ".git",
    ".pytest_cache",
    ".venv",
    "__pycache__",
    "data",
    ".aegis_trash",
}

# Where delete_file moves things instead of unlinking them ("nothing
# important is deleted", applied to files).
TRASH_DIRECTORY = ".aegis_trash"


def is_excluded(path):
    return any(part in EXCLUDED_DIRECTORIES for part in path.parts)


def _first(mapping, *keys):
    """First present, non-empty value among the given keys."""
    for key in keys:
        value = mapping.get(key)

        if value not in (None, ""):
            return value

    return ""


def _missing_path_content(tool, argument):
    """Validate the shared ``path :: content`` wire format: either side
    may be absent even when the encoded string is non-empty (a model
    that proposes a write with no content encodes to ``notes.txt ::``)."""
    if isinstance(argument, dict):
        return Tool.missing_inputs(tool, argument)

    text = str(argument or "")
    path, _, content = text.partition("::")
    missing = []

    if not path.strip():
        missing.append("path")

    if not content.strip():
        missing.append("content")

    return missing


@register_tool
class ListFilesTool(Tool):

    name = "list_files"
    description = (
        "List files in a project folder, optionally by extension."
    )
    capabilities = ("read", "filesystem")
    returns = "A list of matching file paths."
    inputs = (
        ToolParam(
            "folder",
            type="path",
            description="Folder to list; defaults to project root.",
            aliases=("path", "directory"),
        ),
        ToolParam(
            "extension",
            description="Filter by suffix, e.g. .py",
            aliases=("suffix", "pattern"),
        ),
        ToolParam(
            "limit",
            type="integer",
            flag=True,
            description="Max files to return.",
            aliases=("count",),
        ),
    )

    def encode_arguments(self, mapping):
        # Ensure the extension carries its leading dot so the parser
        # treats it as a suffix rather than a folder name.
        extension = mapping.get("extension") or mapping.get("suffix")

        if extension and not str(extension).startswith("."):
            mapping = {**mapping, "extension": "." + str(extension)}

        return super().encode_arguments(mapping)

    def run(self, context, argument):
        folder, extension, limit = self._parse_argument(argument)

        try:
            folder_path = context.resolve_project_path(folder)
        except ValueError as error:
            return ToolResult(self.name, False, str(error))

        if not folder_path.exists() or not folder_path.is_dir():
            return ToolResult(
                self.name, False, f"Folder not found: {folder}"
            )

        files = sorted(
            path
            for path in folder_path.rglob("*")
            if path.is_file() and not is_excluded(path)
        )

        if extension:
            files = [
                path
                for path in files
                if path.suffix.lower() == extension.lower()
            ]

        visible = files[:limit] if limit else files
        details = [
            str(context.relative_path(path)) for path in visible[:200]
        ]

        hidden = len(files) - len(details)

        if hidden > 0:
            details.append(f"... truncated {hidden} more files")

        label = extension if extension else "all"
        shown = len(details) - (1 if hidden > 0 else 0)

        if shown < len(files):
            summary = (
                f"Showing {shown} of {len(files)} {label} files in "
                f"{self._display_path(context, folder_path)}."
            )
        else:
            summary = (
                f"Found {len(files)} {label} files in "
                f"{self._display_path(context, folder_path)}."
            )

        return ToolResult(self.name, True, summary, details=details)

    def _parse_argument(self, argument):
        if not isinstance(argument, str):
            argument = str(argument)

        parts = argument.split()
        folder = "."
        extension = ""
        limit = None
        index = 0

        while index < len(parts):
            part = parts[index]

            if part.startswith("*.") and len(part) > 2:
                extension = part[1:]
            elif part.startswith(".") and len(part) > 1:
                extension = part
            elif part.startswith("--limit="):
                try:
                    limit = int(part.split("=", 1)[1])
                except ValueError:
                    limit = None
            elif part == "--limit" and index + 1 < len(parts):
                try:
                    limit = int(parts[index + 1])
                except ValueError:
                    limit = None
                index += 1
            elif not part.startswith("--"):
                folder = part

            index += 1

        return folder, extension, limit

    def _display_path(self, context, path):
        text = str(context.relative_path(path))
        return "project root" if text == "." else text


@register_tool
class ReadFileTool(Tool):

    name = "read_file"
    description = "Read a text file inside the project folder."
    capabilities = ("read", "filesystem")
    returns = "The file's contents (optionally truncated)."
    inputs = (
        ToolParam(
            "path",
            type="path",
            required=True,
            description="File to read.",
            aliases=("file",),
        ),
        ToolParam(
            "lines",
            type="integer",
            flag=True,
            description="Preview only the first N lines.",
            aliases=("limit",),
        ),
        ToolParam(
            "code_lines",
            type="boolean",
            flag=True,
            description="Skip blank lines.",
        ),
    )

    def run(self, context, argument):
        if not argument:
            return ToolResult(
                self.name, False, "Give me a file path to read."
            )

        raw_path, line_limit, code_lines_only = self._parse_argument(
            argument
        )

        try:
            path = context.resolve_project_path(raw_path)
        except ValueError as error:
            return ToolResult(self.name, False, str(error))

        if not path.exists() or not path.is_file():
            resolved = self._find_unique_file(context, raw_path)

            if not resolved:
                return ToolResult(
                    self.name, False, f"File not found: {raw_path}"
                )

            path = resolved

        content = path.read_text(encoding="utf-8", errors="replace")
        lines = content.splitlines()

        if code_lines_only:
            lines = [line for line in lines if line.strip()]

        preview_limit = line_limit or 80
        preview = lines[:preview_limit]

        if len(lines) > preview_limit:
            preview.append(
                f"... truncated {len(lines) - preview_limit} more lines"
            )

        return ToolResult(
            self.name,
            True,
            f"Read {context.relative_path(path)}.",
            details=preview,
        )

    def _parse_argument(self, argument):
        parts = argument.split()
        line_limit = None
        code_lines_only = False
        path_parts = []
        index = 0

        while index < len(parts):
            part = parts[index]

            if part == "--code-lines":
                code_lines_only = True
                index += 1
                continue

            if part == "--lines" and index + 1 < len(parts):
                try:
                    line_limit = max(1, int(parts[index + 1]))
                except ValueError:
                    line_limit = None

                index += 2
                continue

            path_parts.append(part)
            index += 1

        return " ".join(path_parts), line_limit, code_lines_only

    def _find_unique_file(self, context, raw_path):
        if "/" in raw_path or "\\" in raw_path:
            return None

        matches = [
            path
            for path in context.workspace_root.rglob(raw_path)
            if path.is_file() and not is_excluded(path)
        ]

        return matches[0] if len(matches) == 1 else None


@register_tool
class WriteFileTool(Tool):

    name = "write_file"
    description = "Write text to a file inside the project folder."
    requires_write_permission = True
    capabilities = ("write", "filesystem")
    returns = "Confirmation of the file written."
    inputs = (
        ToolParam(
            "path", type="path", required=True, aliases=("file",)
        ),
        ToolParam(
            "content",
            type="text",
            required=True,
            aliases=("text", "body"),
        ),
    )

    def encode_arguments(self, mapping):
        path = _first(mapping, "path", "file")
        content = _first(mapping, "content", "text", "body")
        return f"{path} :: {content}"

    def missing_inputs(self, argument):
        return _missing_path_content(self, argument)

    def run(self, context, argument):
        if "::" not in argument:
            return ToolResult(
                self.name,
                False,
                "I need a path and content separated by '::', like: "
                "path/to/file :: the text to write.",
            )

        raw_path, content = argument.split("::", 1)
        raw_path = raw_path.strip()
        content = content.strip()

        if not raw_path:
            return ToolResult(
                self.name, False, "Give me a file path to write."
            )

        try:
            path = context.resolve_project_path(raw_path)
        except ValueError as error:
            return ToolResult(self.name, False, str(error))

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content + "\n", encoding="utf-8")

        return ToolResult(
            self.name,
            True,
            f"Wrote {context.relative_path(path)}.",
            changed=True,
        )


@register_tool
class AppendFileTool(Tool):

    name = "append_file"
    description = "Append text to a file inside the project folder."
    requires_write_permission = True
    capabilities = ("write", "filesystem")
    returns = "Confirmation of the text appended."
    inputs = (
        ToolParam(
            "path", type="path", required=True, aliases=("file",)
        ),
        ToolParam(
            "content",
            type="text",
            required=True,
            aliases=("text", "body"),
        ),
    )

    def encode_arguments(self, mapping):
        path = _first(mapping, "path", "file")
        content = _first(mapping, "content", "text", "body")
        return f"{path} :: {content}"

    def missing_inputs(self, argument):
        return _missing_path_content(self, argument)

    def run(self, context, argument):
        if "::" not in argument:
            return ToolResult(
                self.name,
                False,
                "I need a path and content separated by '::', like: "
                "path/to/file :: the text to append.",
            )

        raw_path, content = argument.split("::", 1)
        raw_path = raw_path.strip()
        content = content.strip()

        if not raw_path:
            return ToolResult(
                self.name, False, "Give me a file path to append."
            )

        try:
            path = context.resolve_project_path(raw_path)
        except ValueError as error:
            return ToolResult(self.name, False, str(error))

        path.parent.mkdir(parents=True, exist_ok=True)

        with path.open("a", encoding="utf-8") as handle:
            handle.write(content + "\n")

        return ToolResult(
            self.name,
            True,
            f"Appended to {context.relative_path(path)}.",
            changed=True,
        )


@register_tool
class ReplaceTextTool(Tool):

    name = "replace_text"
    description = "Replace exact text in a project file."
    requires_write_permission = True
    capabilities = ("write", "filesystem")
    returns = "Confirmation of the replacement (must be unique)."
    inputs = (
        ToolParam(
            "path", type="path", required=True, aliases=("file",)
        ),
        ToolParam(
            "old_text",
            type="text",
            required=True,
            description="Exact text to find (must appear once).",
            aliases=("old", "find"),
        ),
        ToolParam(
            "new_text",
            type="text",
            required=True,
            description="Replacement text.",
            aliases=("new", "replace_with"),
        ),
    )

    def encode_arguments(self, mapping):
        path = _first(mapping, "path", "file")
        old_text = _first(mapping, "old_text", "old", "find")
        new_text = _first(mapping, "new_text", "new", "replace_with")
        return f"{path} :: {old_text} => {new_text}"

    def missing_inputs(self, argument):
        if isinstance(argument, dict):
            return Tool.missing_inputs(self, argument)

        text = str(argument or "")
        path, _, replacement = text.partition("::")
        old_text, _, _ = replacement.partition("=>")
        missing = []

        if not path.strip():
            missing.append("path")

        if not old_text.strip():
            missing.append("old_text")

        return missing

    def run(self, context, argument):
        argument = self._normalize_argument(argument)

        if "::" not in argument or "=>" not in argument:
            return ToolResult(
                self.name,
                False,
                "I need the form: path/to/file :: old text => new text.",
            )

        raw_path, replacement = argument.split("::", 1)
        old_text, new_text = replacement.split("=>", 1)
        raw_path = raw_path.strip()
        old_text = old_text.strip()
        new_text = new_text.strip()

        if not raw_path:
            return ToolResult(
                self.name, False, "Give me a file path to edit."
            )

        if not old_text:
            return ToolResult(
                self.name, False, "Give me exact text to replace."
            )

        try:
            path = context.resolve_project_path(raw_path)
        except ValueError as error:
            return ToolResult(self.name, False, str(error))

        if not path.exists() or not path.is_file():
            return ToolResult(
                self.name, False, f"File not found: {raw_path}"
            )

        content = path.read_text(encoding="utf-8", errors="replace")
        occurrences = content.count(old_text)

        if occurrences == 0:
            return ToolResult(
                self.name,
                False,
                "Exact text was not found. No changes made.",
            )

        if occurrences > 1:
            return ToolResult(
                self.name,
                False,
                f"Exact text appeared {occurrences} times. No changes "
                "made because the edit is ambiguous.",
            )

        path.write_text(
            content.replace(old_text, new_text, 1), encoding="utf-8"
        )

        return ToolResult(
            self.name,
            True,
            f"Replaced text in {context.relative_path(path)}.",
            changed=True,
        )

    def _normalize_argument(self, argument):
        if isinstance(argument, dict):
            path = argument.get("path") or argument.get("file") or ""
            old_text = (
                argument.get("old_text")
                or argument.get("old")
                or argument.get("find")
                or ""
            )
            new_text = (
                argument.get("new_text")
                or argument.get("new")
                or argument.get("replace_with")
                or ""
            )

            return f"{path} :: {old_text} => {new_text}"

        return argument if isinstance(argument, str) else str(argument)


@register_tool
class MoveFileTool(Tool):

    name = "move_file"
    description = (
        "Move or rename a file inside the workspace (never overwrites)."
    )
    requires_write_permission = True
    capabilities = ("write", "filesystem")
    returns = "Confirmation of the move."
    inputs = (
        ToolParam(
            "source",
            type="path",
            required=True,
            description="File to move.",
            aliases=("from", "path", "file"),
        ),
        ToolParam(
            "destination",
            type="path",
            required=True,
            description="New path or name.",
            aliases=("to", "target", "new_name"),
        ),
    )

    def encode_arguments(self, mapping):
        source = _first(mapping, "source", "from", "path", "file")
        destination = _first(
            mapping, "destination", "to", "target", "new_name"
        )
        return f"{source} :: {destination}"

    def missing_inputs(self, argument):
        if isinstance(argument, dict):
            return Tool.missing_inputs(self, argument)

        source, _, destination = str(argument or "").partition("::")
        missing = []

        if not source.strip():
            missing.append("source")

        if not destination.strip():
            missing.append("destination")

        return missing

    def run(self, context, argument):
        if "::" not in argument:
            return ToolResult(
                self.name,
                False,
                "I need the form: old/path :: new/path.",
            )

        raw_source, raw_destination = argument.split("::", 1)
        raw_source = raw_source.strip()
        raw_destination = raw_destination.strip()

        try:
            source = context.resolve_project_path(raw_source)
            destination = context.resolve_project_path(raw_destination)
        except ValueError as error:
            return ToolResult(self.name, False, str(error))

        if not source.exists() or not source.is_file():
            return ToolResult(
                self.name, False, f"File not found: {raw_source}"
            )

        if destination.exists():
            return ToolResult(
                self.name,
                False,
                f"{raw_destination} already exists. I won't overwrite "
                "it — pick another name or delete it first.",
            )

        destination.parent.mkdir(parents=True, exist_ok=True)
        source.rename(destination)

        return ToolResult(
            self.name,
            True,
            f"Moved {raw_source} to "
            f"{context.relative_path(destination)}.",
            changed=True,
        )


@register_tool
class DeleteFileTool(Tool):

    name = "delete_file"
    description = (
        "Move a workspace file to the trash folder (recoverable, "
        "never a hard delete)."
    )
    requires_write_permission = True
    capabilities = ("write", "filesystem")
    returns = "Where the file went inside the trash folder."
    inputs = (
        ToolParam(
            "path",
            type="path",
            required=True,
            description="File to trash.",
            aliases=("file", "target"),
        ),
    )

    def run(self, context, argument):
        raw_path = str(argument or "").strip()

        if not raw_path:
            return ToolResult(
                self.name, False, "Give me a file path to delete."
            )

        try:
            path = context.resolve_project_path(raw_path)
        except ValueError as error:
            return ToolResult(self.name, False, str(error))

        if not path.exists() or not path.is_file():
            return ToolResult(
                self.name, False, f"File not found: {raw_path}"
            )

        trash = context.workspace_root / TRASH_DIRECTORY
        trash.mkdir(exist_ok=True)

        target = trash / path.name
        counter = 1

        while target.exists():
            target = trash / f"{path.stem}-{counter}{path.suffix}"
            counter += 1

        path.rename(target)

        return ToolResult(
            self.name,
            True,
            f"Moved {raw_path} to the trash "
            f"({TRASH_DIRECTORY}/{target.name}). Ask me to move it "
            "back if you change your mind.",
            changed=True,
        )


def _split_flags(argument):
    """Parse ``<free text> [--folder X] [--limit N]`` — the wire format
    shared by the find/search tools. The free text may contain spaces
    (a name fragment like ``notes 2026`` or a search phrase), so
    everything that isn't a recognised flag belongs to it."""
    parts = str(argument or "").split()
    text_parts = []
    folder = "."
    limit = None
    index = 0

    while index < len(parts):
        part = parts[index]

        if part == "--folder" and index + 1 < len(parts):
            folder = parts[index + 1]
            index += 2
            continue

        if part == "--limit" and index + 1 < len(parts):
            try:
                limit = max(1, int(parts[index + 1]))
            except ValueError:
                limit = None

            index += 2
            continue

        text_parts.append(part)
        index += 1

    return " ".join(text_parts).strip().strip("\"'"), folder, limit


@register_tool
class FindFilesTool(Tool):

    name = "find_files"
    description = (
        "Find files in the workspace by name fragment, glob, or "
        "extension."
    )
    capabilities = ("read", "filesystem")
    returns = "Matching file paths (capped)."
    inputs = (
        ToolParam(
            "pattern",
            required=True,
            description=(
                "Name fragment (invoice), glob (invoice*), or "
                "extension (.pdf)."
            ),
            aliases=("name", "query", "extension"),
        ),
        ToolParam(
            "folder",
            type="path",
            flag=True,
            description="Folder to search; defaults to the workspace root.",
            aliases=("path", "directory"),
        ),
        ToolParam(
            "limit",
            type="integer",
            flag=True,
            description="Max results (default 100).",
            aliases=("count",),
        ),
    )

    MAX_RESULTS = 100

    def run(self, context, argument):
        pattern, folder, limit = _split_flags(argument)

        if not pattern:
            return ToolResult(
                self.name,
                False,
                "Give me a name, glob, or extension to find.",
            )

        try:
            folder_path = context.resolve_project_path(folder)
        except ValueError as error:
            return ToolResult(self.name, False, str(error))

        if not folder_path.exists() or not folder_path.is_dir():
            return ToolResult(
                self.name, False, f"Folder not found: {folder}"
            )

        limit = limit or self.MAX_RESULTS
        matches = []
        total = 0

        for path in sorted(folder_path.rglob("*")):
            if not path.is_file() or is_excluded(path):
                continue

            if not self._matches(path.name, pattern):
                continue

            total += 1

            if len(matches) < limit:
                matches.append(str(context.relative_path(path)))

        if total > len(matches):
            matches.append(
                f"... {total - len(matches)} more matches not shown"
            )

        summary = (
            f"Found {total} files matching '{pattern}'."
            if total
            else f"No files matching '{pattern}'."
        )

        return ToolResult(self.name, True, summary, details=matches)

    @staticmethod
    def _matches(name, pattern):
        name = name.lower()
        pattern = pattern.lower()

        if any(char in pattern for char in "*?["):
            # A bare glob like invoice* should match invoice-06.pdf.
            if not pattern.endswith("*") and "." not in pattern:
                pattern += "*"

            return fnmatch.fnmatch(name, pattern)

        if pattern.startswith("."):
            return name.endswith(pattern)

        return pattern in name


# Suffixes search_text never opens: binary or opaque formats where a
# byte-level substring match would be meaningless or misleading.
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".bmp", ".webp",
    ".exe", ".dll", ".so", ".bin", ".pyc",
    ".zip", ".gz", ".tar", ".7z", ".rar",
    ".db", ".sqlite", ".sqlite3",
    ".pdf", ".docx", ".xlsx", ".pptx",
    ".woff", ".woff2", ".ttf", ".otf",
    ".mp3", ".mp4", ".wav", ".avi", ".mov",
}


@register_tool
class SearchTextTool(Tool):

    name = "search_text"
    description = (
        "Find workspace files whose text contents contain a phrase."
    )
    capabilities = ("read", "filesystem")
    returns = "Files containing the phrase, with the first matching line."
    inputs = (
        ToolParam(
            "query",
            required=True,
            description="Text to look for (case-insensitive).",
            aliases=("text", "phrase"),
        ),
        ToolParam(
            "folder",
            type="path",
            flag=True,
            description="Folder to search; defaults to the workspace root.",
            aliases=("path", "directory"),
        ),
        ToolParam(
            "limit",
            type="integer",
            flag=True,
            description="Max files to report (default 25).",
            aliases=("count",),
        ),
    )

    MAX_RESULTS = 25
    MAX_FILE_BYTES = 512_000

    def run(self, context, argument):
        query, folder, limit = _split_flags(argument)

        if not query:
            return ToolResult(
                self.name, False, "Give me text to search for."
            )

        try:
            folder_path = context.resolve_project_path(folder)
        except ValueError as error:
            return ToolResult(self.name, False, str(error))

        if not folder_path.exists() or not folder_path.is_dir():
            return ToolResult(
                self.name, False, f"Folder not found: {folder}"
            )

        limit = limit or self.MAX_RESULTS
        needle = query.lower()
        hits = []
        total = 0

        for path in sorted(folder_path.rglob("*")):
            if not path.is_file() or is_excluded(path):
                continue

            if path.suffix.lower() in BINARY_SUFFIXES:
                continue

            try:
                if path.stat().st_size > self.MAX_FILE_BYTES:
                    continue

                text = path.read_text(
                    encoding="utf-8", errors="replace"
                )
            except OSError:
                continue

            line = self._first_matching_line(text, needle)

            if line is None:
                continue

            total += 1

            if len(hits) < limit:
                number, snippet = line
                hits.append(
                    f"{context.relative_path(path)}:{number}: "
                    f"{snippet}"
                )

        if total > len(hits):
            hits.append(f"... {total - len(hits)} more files not shown")

        summary = (
            f"Found '{query}' in {total} files."
            if total
            else f"No files contain '{query}'."
        )

        return ToolResult(self.name, True, summary, details=hits)

    @staticmethod
    def _first_matching_line(text, needle):
        for number, line in enumerate(text.splitlines(), start=1):
            if needle in line.lower():
                return number, line.strip()[:120]

        return None
