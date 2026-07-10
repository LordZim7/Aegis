"""Provider registry: the plug point for LLM backends.

Two ways to register:

- ``@register_provider("name")`` — bind one exact provider name to a
  class (e.g. "mock", "openai").
- ``@register_backend("prefix")`` — bind a *backend* to a name prefix so
  that any provider named ``prefix`` or ``prefix_<variant>`` resolves to
  it. This is what lets you add a new model with **no code change**:
  drop a ``"ollama_mistral": {...}`` block into config.json's ``models``
  and point ``provider`` at it — the "ollama" backend handles it.

Create with ``create_provider("name", config)``; exact registrations win,
then the longest matching backend prefix. ``aegis/providers/__init__.py``
imports the builtin provider modules so their registrations run.
"""

_PROVIDERS = {}
_BACKENDS = {}


def register_provider(name):
    def decorator(cls):
        cls.name = name
        _PROVIDERS[name] = cls
        return cls

    return decorator


def register_backend(prefix):
    """Handle any provider named ``prefix`` or ``prefix_<variant>``."""

    def decorator(cls):
        _BACKENDS[prefix] = cls
        return cls

    return decorator


def _resolve(name):
    if name in _PROVIDERS:
        return _PROVIDERS[name]

    # Longest prefix wins, so "openai_azure" beats a hypothetical "open".
    matches = [
        (prefix, cls)
        for prefix, cls in _BACKENDS.items()
        if name == prefix or name.startswith(prefix + "_")
    ]

    if matches:
        return max(matches, key=lambda pair: len(pair[0]))[1]

    return None


def create_provider(name, config):
    cls = _resolve(name)

    if cls is None:
        available = ", ".join(sorted(set(_PROVIDERS) | set(_BACKENDS)))
        raise ValueError(
            f"Unknown provider '{name}'. Available: {available}"
        )

    provider = cls(config)
    # The instance answers to the name it was created under, not the
    # session's active provider — this is what lets a second instance
    # (e.g. a structured-role delegate) resolve its own model block.
    provider.name = name
    return provider


def list_providers(config=None):
    """Selectable provider names: every explicit registration, plus any
    model set defined in config (each of those is selectable because a
    backend prefix resolves it)."""
    names = set(_PROVIDERS)

    if config is not None:
        names.update((getattr(config, "data", {}) or {}).get("models", {}))

    return sorted(names)
