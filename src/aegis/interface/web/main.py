"""Entry point for the Aegis web interface."""

import os
import threading
import webbrowser

from aegis.config import Config
from aegis.interface.engine import AegisEngine
from aegis.interface.session import AegisSession
from aegis.interface.web.server import build_server


def main(config_path=None, project_root=None, open_browser=None):
    if open_browser is None:
        open_browser = os.getenv("AEGIS_NO_BROWSER") != "1"
    config = Config.load(config_path, project_root)
    session = AegisSession(config)
    engine = AegisEngine(session)

    # Startup reflection + cognitive rhythm, like the other interfaces.
    engine.run_startup_reflection()
    engine.start_rhythm()

    server, port = build_server(engine)
    url = f"http://127.0.0.1:{port}/"

    print("=" * 46)
    print(f"  Aegis is running at  {url}")
    print("  Press Ctrl+C to stop.")
    print("=" * 46)

    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nAegis shutting down.")
        server.shutdown()
