"""Aegis 1.0 web launcher: python web.py

Starts a local server and opens the graphical web interface in your
browser. Works with or without the venv install.
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent

try:
    from aegis.interface.web.main import main
except ModuleNotFoundError:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    from aegis.interface.web.main import main


if __name__ == "__main__":
    main(project_root=PROJECT_ROOT)
