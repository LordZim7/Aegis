"""OpenAI provider. Needs the OPENAI_API_KEY environment variable."""

import os

from aegis.providers.base import Provider
from aegis.providers.registry import register_backend, register_provider


# "openai" plus any "openai_<variant>" model set defined in config.
@register_backend("openai")
@register_provider("openai")
class OpenAIProvider(Provider):

    def __init__(self, config):
        super().__init__(config)

        api_key = os.getenv("OPENAI_API_KEY")

        if not api_key:
            raise RuntimeError(
                "OPENAI_API_KEY environment variable is not set."
            )

        from openai import OpenAI

        self.client = OpenAI(api_key=api_key)

    def _chat(self, prompt, role="default"):
        response = self.client.chat.completions.create(
            model=self.config.model_for(role, provider=self.name),
            messages=[{"role": "user", "content": prompt}],
        )

        return response.choices[0].message.content.strip()
