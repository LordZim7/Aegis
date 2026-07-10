"""Project inspection tools."""

import subprocess
from collections import Counter

from aegis.tools.base import Tool, ToolResult
from aegis.tools.builtin.files import EXCLUDED_DIRECTORIES, is_excluded
from aegis.tools.registry import register_tool


@register_tool
class ProjectStatusTool(Tool):

    name = "project_status"
    description = "Show git status and a quick project health summary."
    capabilities = ("read", "process")
    returns = "The short git status of the working tree."

    def run(self, context, argument):
        result = subprocess.run(
            ["git", "status", "--short"],
            cwd=context.project_root,
            capture_output=True,
            text=True,
            check=False,
        )

        details = result.stdout.strip().splitlines()

        if not details:
            details = ["Working tree is clean."]

        return ToolResult(
            self.name,
            result.returncode == 0,
            "Project status checked.",
            details=details,
        )


@register_tool
class ProjectSummaryTool(Tool):

    name = "project_summary"
    description = "Inspect project files and summarize the project."
    capabilities = ("read", "filesystem")
    returns = "File counts by area and type across the project."

    TEXT_EXTENSIONS = {
        ".bat",
        ".cfg",
        ".ini",
        ".json",
        ".md",
        ".py",
        ".txt",
        ".toml",
        ".yaml",
        ".yml",
    }

    def run(self, context, argument):
        files = sorted(
            path
            for path in context.project_root.rglob("*")
            if path.is_file() and not is_excluded(path)
        )

        text_files = [
            path
            for path in files
            if path.suffix.lower() in self.TEXT_EXTENSIONS
        ]
        extension_counts = Counter(
            path.suffix.lower() or "<none>" for path in files
        )
        top_level_counts = Counter(
            self._top_level(context, path) for path in files
        )

        details = [
            "Project Summary",
            "---------------",
            f"- Total files inspected: {len(files)}",
            f"- Text/code files: {len(text_files)}",
            "- Ignored generated/local folders: "
            + ", ".join(sorted(EXCLUDED_DIRECTORIES)),
            "",
            "Top-level areas:",
        ]
        details.extend(
            f"- {name}: {count} files"
            for name, count in sorted(top_level_counts.items())
        )
        details.append("")
        details.append("File types:")
        details.extend(
            f"- {extension}: {count}"
            for extension, count in sorted(extension_counts.items())
        )

        return ToolResult(
            self.name,
            True,
            f"Inspected {len(files)} project files "
            f"({len(text_files)} readable text/code files).",
            details=details,
        )

    def _top_level(self, context, path):
        parts = context.relative_to_project(path).parts
        return "project root" if len(parts) == 1 else parts[0]
