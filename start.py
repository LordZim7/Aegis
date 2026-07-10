"""Aegis 1.0 launcher: python start.py

(Named start.py, not aegis.py, so it never shadows the installed
aegis package.)
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent

try:
    from aegis.interface.repl import main
except ModuleNotFoundError:
    # Running outside the venv: import straight from src/.
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    from aegis.interface.repl import main


if __name__ == "__main__":
    main(project_root=PROJECT_ROOT)
