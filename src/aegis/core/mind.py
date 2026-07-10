"""The Mind: the container every interface and provider reads from."""

from aegis.memory.knowledge_system import KnowledgeSystem


class Mind:

    def __init__(self, matcher, retriever=None):
        self.knowledge = KnowledgeSystem(matcher, retriever)
        self.state = {}
