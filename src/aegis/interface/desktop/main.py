"""Entry point for the Aegis desktop interface."""

from aegis.config import Config
from aegis.interface.desktop.app import run
from aegis.interface.engine import AegisEngine
from aegis.interface.session import AegisSession


def main(config_path=None, project_root=None):
    config = Config.load(config_path, project_root)
    session = AegisSession(config)
    engine = AegisEngine(session)
    run(engine)
