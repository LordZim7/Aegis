"""Aegis 1.0 desktop launcher: python desktop.py

Opens the graphical interface. Works with or without the venv install
(falls back to importing from src/ like start.py).
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent

try:
    from aegis.interface.desktop.main import main
except ModuleNotFoundError:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
    from aegis.interface.desktop.main import main


if __name__ == "__main__":
    main(project_root=PROJECT_ROOT)
