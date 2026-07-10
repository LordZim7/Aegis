"""Rule-based natural language tool router.

Runs BEFORE the LLM agent controller: deterministic phrases map straight
to tools or plans so common requests never depend on model behavior.
Returns a request dict, a ToolPlan, or None (which hands off to the LLM).
"""

import re

from aegis.tools.plan import ToolPlan


class NaturalToolRouter:

    def parse(self, message):
        lowered = message.lower()
        allow_write = self._has_write_permission(lowered)

        plan = self._parse_plan(message)

        if plan:
            return plan

        if self._asks_for_tests(lowered):
            return {
                "tool": "run_tests",
                "argument": "",
                "allow_write": False,
            }

        if self._asks_for_project_status(lowered):
            return {
                "tool": "project_status",
                "argument": "",
                "allow_write": False,
            }

        web_search = self._parse_web_search(message)

        if web_search:
            return web_search

        file_find = self._parse_file_find(message)

        if file_find:
            return file_find

        file_move = self._parse_file_move(message, allow_write)

        if file_move:
            return file_move

        file_delete = self._parse_file_delete(message, allow_write)

        if file_delete:
            return file_delete

        file_write = self._parse_file_write(message, allow_write)

        if file_write:
            return file_write

        file_append = self._parse_file_append(message, allow_write)

        if file_append:
            return file_append

        file_replace = self._parse_file_replace(message, allow_write)

        if file_replace:
            return file_replace

        file_listing = self._parse_file_listing(message)

        if file_listing:
            return file_listing

        file_read = self._parse_file_read(message)

        if file_read:
            return file_read

        return None

    def _parse_plan(self, message):
        lowered = message.lower()

        if (
            "project health" in lowered
            or "check health" in lowered
            or "is the project healthy" in lowered
            or "check the project" in lowered
        ):
            return ToolPlan(
                name="project_health",
                steps=[
                    {
                        "tool": "project_status",
                        "argument": "",
                        "allow_write": False,
                    },
                    {
                        "tool": "run_tests",
                        "argument": "",
                        "allow_write": False,
                    },
                ],
            )

        if (
            "code overview" in lowered
            or "project overview" in lowered
            or "show me the codebase" in lowered
            or "summarize the codebase" in lowered
            or "summarise the codebase" in lowered
            or self._asks_for_project_summary(lowered)
        ):
            return ToolPlan(
                name="project_summary",
                steps=[
                    {
                        "tool": "project_summary",
                        "argument": "",
                        "allow_write": False,
                    },
                    {
                        "tool": "project_status",
                        "argument": "",
                        "allow_write": False,
                    },
                ],
            )

        if (
            "memory overview" in lowered
            or "check memory" in lowered
            or "search memory for" in lowered
        ):
            return ToolPlan(
                name="memory_overview",
                steps=[
                    {
                        "tool": "memory_search",
                        "argument": self._memory_query(message),
                        "allow_write": False,
                    }
                ],
            )

        return None

    def _asks_for_project_summary(self, lowered):
        return (
            "summarize" in lowered
            or "summarise" in lowered
            or "sumerrise" in lowered
            or "sumarise" in lowered
            or "sumarize" in lowered
            or "summary" in lowered
        ) and (
            "project" in lowered
            or "project folder" in lowered
            or "files" in lowered
            or "code" in lowered
        )

    def _memory_query(self, message):
        match = re.search(
            r"search memory for\s+(.+)", message, re.IGNORECASE
        )

        if match:
            return match.group(1).strip()

        return message

    def _has_write_permission(self, lowered):
        return (
            "--allow-write" in lowered
            or "allow write" in lowered
            or "you can write" in lowered
            or "permission to write" in lowered
        )

    def _asks_for_tests(self, lowered):
        return (
            "run tests" in lowered
            or "run the tests" in lowered
            or "test suite" in lowered
        )

    def _asks_for_project_status(self, lowered):
        return (
            "project status" in lowered
            or "git status" in lowered
            or "working tree" in lowered
        )

    def _parse_web_search(self, message):
        """Explicit web-search phrasing. Requires an internet keyword so
        it never collides with in-memory 'search memory for ...'."""
        query = self._web_query(message)

        if not query:
            return None

        return {
            "tool": "web_search",
            "argument": query,
            "allow_write": False,
        }

    def _web_query(self, message):
        patterns = [
            r"search (?:the )?web for\s+(.+)",
            r"search (?:the )?internet for\s+(.+)",
            r"search online for\s+(.+)",
            r"\bgoogle\s+(.+)",
            r"look up\s+(.+?)\s+(?:online|on the (?:web|internet))",
            r"search for\s+(.+?)\s+(?:online|on the (?:web|internet))",
            r"what'?s the latest (?:on|about)\s+(.+)",
            r"latest news (?:on|about)\s+(.+)",
            r"(?:search|find) (?:the )?(?:web|internet) (?:for )?(.+)",
        ]

        for pattern in patterns:
            match = re.search(pattern, message, re.IGNORECASE)

            if match:
                query = match.group(1).strip().rstrip("?.!")

                if query:
                    return query

        return None

    # Words users say for file types, mapped to the suffix to find.
    EXTENSION_WORDS = {
        "pdf": ".pdf",
        "docx": ".docx",
        "doc": ".docx",
        "word": ".docx",
        "txt": ".txt",
        "text": ".txt",
        "md": ".md",
        "markdown": ".md",
        "python": ".py",
        "py": ".py",
        "csv": ".csv",
        "xlsx": ".xlsx",
        "spreadsheet": ".xlsx",
        "json": ".json",
        "html": ".html",
        "image": ".png",
        "png": ".png",
        "jpg": ".jpg",
        "jpeg": ".jpg",
    }

    def _parse_file_find(self, message):
        """Deterministic find/search phrasing (B1): "find all my pdfs",
        "find files named invoice*", "where are my .docx files",
        "search my files for guitar". Only fires when the request is
        clearly about files — a bare "where are my keys" stays
        conversational."""
        content_search = re.search(
            r"search (?:my |the )?(?:files|workspace|folder) for\s+(.+)",
            message,
            re.IGNORECASE,
        )

        if content_search:
            query = content_search.group(1).strip().rstrip("?.!")

            return {
                "tool": "search_text",
                "argument": query,
                "allow_write": False,
            }

        named = re.search(
            r"find (?:all )?(?:my |the )?files? "
            r"(?:named|called|matching)\s+(.+)",
            message,
            re.IGNORECASE,
        )

        if named:
            pattern = (
                named.group(1).strip().strip("\"'").rstrip("?.!")
            )

            return {
                "tool": "find_files",
                "argument": pattern,
                "allow_write": False,
            }

        general = re.search(
            r"\b(?:find|where (?:are|is)) (?:all )?(?:my |the )?"
            r"(.+?)\s*[?.!]*$",
            message,
            re.IGNORECASE,
        )

        if not general:
            return None

        subject = general.group(1).strip()
        pattern = self._find_pattern(subject)

        if not pattern:
            return None

        return {
            "tool": "find_files",
            "argument": pattern,
            "allow_write": False,
        }

    def _find_pattern(self, subject):
        """Turn "pdf files" / "pdfs" / ".docx documents" / "invoice
        files" into a find_files pattern — or "" when the subject isn't
        clearly about files (so conversation keeps it)."""
        words = subject.lower().split()

        file_words = {"file", "files", "docs", "documents", "doc"}
        mentions_files = any(word in file_words for word in words)
        rest = [word for word in words if word not in file_words]

        if not rest:
            return "*" if mentions_files else ""

        # A known file-type word (possibly plural): "*.pdf".
        for word in rest:
            singular = word.rstrip("s") if len(word) > 2 else word

            if word.startswith("."):
                return "*" + word

            if singular in self.EXTENSION_WORDS and len(rest) == 1:
                return "*" + self.EXTENSION_WORDS[singular]

        # Anything else is a name fragment, but only when the user
        # actually said "files"/"docs" — otherwise it's conversation.
        if mentions_files:
            return " ".join(rest)

        return ""

    def _parse_file_listing(self, message):
        lowered = message.lower()

        if (
            "list" not in lowered
            and "show" not in lowered
            and "name" not in lowered
        ):
            return None

        if (
            "file" not in lowered
            and "files" not in lowered
            and "python" not in lowered
        ):
            return None

        extension = self._find_extension(message)

        if not extension and "python" in lowered:
            extension = ".py"

        folder = self._find_folder(message)
        argument = folder

        if extension:
            argument = f"{folder} {extension}"

        count = self._find_count(message)

        if count:
            argument = f"{argument} --limit {count}"

        return {
            "tool": "list_files",
            "argument": argument,
            "allow_write": False,
        }

    def _parse_file_read(self, message):
        lowered = message.lower()

        if not (
            "read " in lowered
            or "open " in lowered
            or "show me " in lowered
            or "show " in lowered
            or "tell me " in lowered
            or "first " in lowered
        ):
            return None

        match = re.search(
            r"(?P<path>[\w./\\-]+\.[a-zA-Z0-9]+)", message
        )

        if not match:
            return None

        line_limit = self._find_line_limit(message)
        argument = match.group("path")

        if line_limit:
            argument = f"{argument} --lines {line_limit}"

        if "lines of code" in lowered:
            argument = f"{argument} --code-lines"

        return {
            "tool": "read_file",
            "argument": argument,
            "allow_write": False,
        }

    # A path-ish token: something with a dot-extension, optionally with
    # folders. Used by the move/delete phrases so "delete my doubts"
    # stays conversational.
    _PATH_TOKEN = r"[\w./\\ -]*?[\w-]+\.[A-Za-z0-9]+"

    def _parse_file_move(self, message, allow_write):
        match = re.search(
            rf"\b(?:rename|move)\s+(?:the file\s+|my\s+|your\s+)?"
            rf"({self._PATH_TOKEN})\s+(?:to|into|as)\s+"
            rf"({self._PATH_TOKEN})",
            message,
            re.IGNORECASE,
        )

        if not match:
            return None

        source = match.group(1).strip().strip("\"'")
        destination = match.group(2).strip().strip("\"'")

        return {
            "tool": "move_file",
            "argument": f"{source} :: {destination}",
            "allow_write": allow_write,
        }

    def _parse_file_delete(self, message, allow_write):
        match = re.search(
            rf"\b(?:delete|remove|trash|bin)\s+"
            rf"(?:the file\s+|my\s+|your\s+)?"
            rf"({self._PATH_TOKEN})",
            message,
            re.IGNORECASE,
        )

        if not match:
            return None

        path = match.group(1).strip().strip("\"'")

        return {
            "tool": "delete_file",
            "argument": path,
            "allow_write": allow_write,
        }

    def _parse_file_write(self, message, allow_write):
        lowered = message.lower()

        if not any(
            phrase in lowered
            for phrase in [
                "create file",
                "create a file",
                "make file",
                "make a file",
                "write file",
                "write a file",
                "save a file",
                "save file",
                "save that to",
                "save this to",
                "save it to",
                "save it as",
            ]
        ):
            return None

        path = self._find_path(message)

        if not path:
            return None

        content = self._find_content(message) or ""

        return {
            "tool": "write_file",
            "argument": f"{path} :: {content}",
            "allow_write": allow_write,
        }

    def _parse_file_append(self, message, allow_write):
        lowered = message.lower()

        if not any(
            phrase in lowered
            for phrase in [
                "edit file",
                "edit this file",
                "append file",
                "add to file",
                "add this to",
                "put this in",
            ]
        ):
            return None

        path = self._find_path(message)

        if not path:
            return None

        content = self._find_content(message)

        if not content:
            return None

        return {
            "tool": "append_file",
            "argument": f"{path} :: {content}",
            "allow_write": allow_write,
        }

    def _parse_file_replace(self, message, allow_write):
        lowered = message.lower()

        if "replace" not in lowered:
            return None

        path = self._find_path(message)

        if not path:
            return None

        old_text, new_text = self._find_replacement(message)

        if not old_text:
            return None

        return {
            "tool": "replace_text",
            "argument": f"{path} :: {old_text} => {new_text}",
            "allow_write": allow_write,
        }

    def _find_extension(self, message):
        match = re.search(r"\.[a-zA-Z0-9]+", message)
        return match.group(0) if match else ""

    def _find_line_limit(self, message):
        match = re.search(
            r"\b(?:first|top)\s+(\d+)\s+lines?", message, re.IGNORECASE
        )
        return int(match.group(1)) if match else None

    def _find_count(self, message):
        match = re.search(
            r"\b(?:name|list|show)\s+(\d+)\b", message, re.IGNORECASE
        )
        return int(match.group(1)) if match else None

    def _find_path(self, message):
        quoted = re.search(r'"([^"]+\.[^"]+)"', message)

        if quoted:
            return quoted.group(1)

        single_quoted = re.search(r"'([^']+\.[^']+)'", message)

        if single_quoted:
            return single_quoted.group(1)

        match = re.search(
            r"(?P<path>[\w./\\-]+\.[a-zA-Z0-9]+)", message
        )

        return match.group("path") if match else ""

    def _find_content(self, message):
        marker_match = re.search(
            r"\s::\s*(?P<content>.+)", message, re.DOTALL
        )

        if marker_match:
            return self._strip_permission(
                marker_match.group("content").strip()
            )

        quoted_segments = re.findall(r'"([^"]+)"', message)

        if len(quoted_segments) >= 2:
            return self._strip_permission(quoted_segments[-1].strip())

        single_quoted_segments = re.findall(r"'([^']+)'", message)

        if len(single_quoted_segments) >= 2:
            return self._strip_permission(
                single_quoted_segments[-1].strip()
            )

        content_match = re.search(
            r"\b(?:with|saying|that says|containing|add to it|add)"
            r"\s+(.+)",
            message,
            re.IGNORECASE | re.DOTALL,
        )

        if content_match:
            return self._strip_permission(
                content_match.group(1).strip()
            )

        return ""

    def _find_replacement(self, message):
        marker_match = re.search(
            r"\s::\s*(?P<old>.+?)\s*=>\s*(?P<new>.+)",
            message,
            re.DOTALL,
        )

        if marker_match:
            return (
                self._strip_permission(
                    marker_match.group("old").strip()
                ),
                self._strip_permission(
                    marker_match.group("new").strip()
                ),
            )

        quoted_segments = re.findall(r'"([^"]+)"', message)

        if len(quoted_segments) >= 3:
            return (
                quoted_segments[0].strip(),
                self._strip_permission(quoted_segments[1].strip()),
            )

        single_quoted_segments = re.findall(r"'([^']+)'", message)

        if len(single_quoted_segments) >= 3:
            return (
                single_quoted_segments[0].strip(),
                self._strip_permission(
                    single_quoted_segments[1].strip()
                ),
            )

        replace_match = re.search(
            r"\breplace\s+(.+?)\s+\b(?:with|to)\b\s+(.+)",
            message,
            re.IGNORECASE | re.DOTALL,
        )

        if replace_match:
            return (
                replace_match.group(1).strip(),
                self._strip_permission(replace_match.group(2).strip()),
            )

        return "", ""

    def _strip_permission(self, text):
        cleaned = text

        for phrase in [
            "--allow-write",
            "allow write",
            "you can write",
            "permission to write",
        ]:
            cleaned = re.sub(
                re.escape(phrase), "", cleaned, flags=re.IGNORECASE
            )

        return cleaned.strip()

    def _find_folder(self, message):
        lowered = message.lower()

        if (
            "project folder" in lowered
            or "project root" in lowered
            or "current folder" in lowered
            or "current directory" in lowered
        ):
            return "."

        quoted = re.search(r'"([^"]+)"', message)

        if quoted:
            return quoted.group(1)

        single_quoted = re.search(r"'([^']+)'", message)

        if single_quoted:
            return single_quoted.group(1)

        in_folder = re.search(
            r"\b(?:in|inside|under|from)\s+([\w./\\-]+)",
            message,
            re.IGNORECASE,
        )

        if in_folder:
            folder = in_folder.group(1)

            if folder.lower() in {"the", "this", "project", "current"}:
                return "."

            return folder

        return "."
