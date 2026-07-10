"""Test runner tool."""

import subprocess
import sys

from aegis.tools.base import Tool, ToolResult
from aegis.tools.registry import register_tool


@register_tool
class TestRunnerTool(Tool):

    name = "run_tests"
    description = "Run the Python test suite."
    capabilities = ("read", "process")
    returns = "pytest's pass/fail summary and output."

    def run(self, context, argument):
        venv_python = (
            context.project_root / ".venv" / "Scripts" / "python.exe"
        )
        python = (
            str(venv_python) if venv_python.exists() else sys.executable
        )

        result = subprocess.run(
            [python, "-m", "pytest", "-q"],
            cwd=context.project_root,
            capture_output=True,
            text=True,
            check=False,
        )

        output = result.stdout.strip() or result.stderr.strip()

        return ToolResult(
            self.name,
            result.returncode == 0,
            "Test suite finished.",
            details=output.splitlines(),
        )
