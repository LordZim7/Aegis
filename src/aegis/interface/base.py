"""Interface extension contract.

An interface is any way of talking to Aegis (REPL today; web, voice, or
API later). It receives a fully built AegisSession — config, mind, memory
store, provider, tools — and drives the conversation however it likes.
Every interface gets the same brain.
"""


class Interface:

    def run(self, session):
        raise NotImplementedError
