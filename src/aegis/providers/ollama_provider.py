"""Local Ollama provider — the default (DD-009: private, offline, free).

Requires the Ollama server running locally (https://ollama.com) with the
configured model pulled, e.g.: ollama pull qwen2.5:7b
"""

from aegis.providers.base import Provider
from aegis.providers.registry import register_backend, register_provider


# register_backend("ollama") means any provider named "ollama_<model>"
# resolves here automatically — add a new local model by editing only
# config.json, no code change. The explicit names below keep the known
# variants listed in menus even before they appear in config.
@register_backend("ollama")
@register_provider("ollama_qwen")
@register_provider("ollama_gemma")
@register_provider("ollama_llama3")
class OllamaProvider(Provider):

    def __init__(self, config):
        super().__init__(config)

        import ollama

        self.client = ollama.Client()

    def _chat(self, prompt, role="default"):
        response = self.client.chat(
            model=self.config.model_for(role, provider=self.name),
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ],
        )

        return response["message"]["content"].strip()