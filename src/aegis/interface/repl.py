"""The REPL interface: banner, startup reflection, input loop."""

from aegis.config import Config
from aegis.interface.base import Interface
from aegis.interface.chat import ChatSession
from aegis.interface.commands import CommandHandler
from aegis.interface.session import AegisSession


def banner(name, version):
    print("=" * 50)
    print(f"{name.upper():^50}")
    print(f"{'Version ' + version:^50}")
    print("=" * 50)
    print()


class ReplInterface(Interface):

    def run(self, session):
        config = session.config

        banner(config.name, config.version)

        print(f"Good to see you, {config.owner}.")
        print()
        print(f"Mission: {config.mission}")
        print()

        reports = session.scheduler.run_due()

        for report in reports:
            kind = report.get("kind", "reflection")
            highlights = {
                key: value
                for key, value in report.items()
                if key != "kind" and value
            }

            if highlights:
                print(f"{kind.capitalize()} reflection ran: {highlights}")
            else:
                print(
                    f"{kind.capitalize()} reflection ran: nothing to do."
                )

        if reports:
            print()

        chat = ChatSession(session)
        commands = CommandHandler(session, chat)
        session.rhythm.start()

        commands._show_memory()
        print(
            "Aegis is online. Type /help for commands or /quit to close."
        )
        print()

        while True:
            try:
                message = input(f"{config.owner} > ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                print("Aegis shutting down.")
                return

            if not message:
                continue

            session.rhythm.notice_activity()

            with session.cognition_lock:
                outcome = commands.handle(message)

                if outcome == "quit":
                    print("Aegis shutting down.")
                    return

                if outcome:
                    continue

                chat.handle(message)


def main(config_path=None, project_root=None):
    config = Config.load(config_path, project_root)
    session = AegisSession(config)
    ReplInterface().run(session)
