"""Runtime configuration.

Config is loaded from config/config.json and written back when the user
changes provider, model, or access mode at runtime. Model selection is
role-based (DD-009): each provider maps roles (default/planner/reflection)
to a model name.
"""

import json
from pathlib import Path


DEFAULT_CONFIG_PATH = Path("config") / "config.json"


class Config:

    def __init__(self, data, path, project_root):
        self.data = data
        self.path = path
        self.project_root = project_root

    @classmethod
    def load(cls, path=None, project_root=None):
        project_root = Path(project_root or Path.cwd()).resolve()
        path = Path(path) if path else project_root / DEFAULT_CONFIG_PATH

        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)

        return cls(data, path, project_root)

    def save(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(self.data, handle, indent=4)
            handle.write("\n")

    # -- basic fields -------------------------------------------------

    @property
    def name(self):
        return self.data.get("name", "Aegis")

    @property
    def version(self):
        return self.data.get("version", "1.0.0")

    @property
    def owner(self):
        return self.data.get("owner", "Gavin")

    @property
    def mission(self):
        return self.data.get("mission", "")

    @property
    def access_mode(self):
        return self.data.get("access_mode", "safe")

    @access_mode.setter
    def access_mode(self, value):
        self.data["access_mode"] = value

    @property
    def provider_name(self):
        return self.data.get("provider", "ollama")

    @provider_name.setter
    def provider_name(self, value):
        self.data["provider"] = value

    @property
    def structured_provider_name(self):
        """Optional provider that carries the structured (JSON) calls —
        perception, agent actions, tool plans — while ``provider`` keeps
        the conversation. None/empty means the chat provider does both.
        Lets a local-first setup reach for a strong model on exactly the
        calls weak models fumble (M6)."""
        return self.data.get("structured_provider") or None

    # -- models -------------------------------------------------------

    def model_for(self, role="default", provider=None):
        provider = provider or self.provider_name
        models = self.data.get("models", {}).get(provider, {})

        if role in models:
            return models[role]

        return models.get("default", "")

    def set_model(self, model, role="default", provider=None):
        provider = provider or self.provider_name
        self.data.setdefault("models", {}).setdefault(provider, {})
        self.data["models"][provider][role] = model

    def provider_models(self, provider=None):
        provider = provider or self.provider_name
        return dict(self.data.get("models", {}).get(provider, {}))

    def model_tier(self, provider=None):
        """Declared capability tier for a provider's model: 'strong' or
        'weak'. Defaults to 'weak' — the safe assumption, so the
        architecture leans on deterministic scaffolding unless a model is
        explicitly trusted with more latitude."""
        provider = provider or self.provider_name
        tier = self.data.get("model_tiers", {}).get(provider, "weak")

        return tier if tier in ("strong", "weak") else "weak"

    # -- workspace ----------------------------------------------------

    @property
    def workspace_root(self):
        """The active working directory for file tools. Defaults to the
        Aegis project root when none has been granted."""
        root = self.data.get("workspace", {}).get("root")

        return Path(root) if root else self.project_root

    @property
    def granted_roots(self):
        return list(
            self.data.get("workspace", {}).get("granted_roots", [])
        )

    def set_workspace(self, path):
        path = str(path)
        workspace = self.data.setdefault("workspace", {})
        workspace["root"] = path

        granted = workspace.setdefault("granted_roots", [])
        if path not in granted:
            granted.append(path)

    def clear_workspace(self):
        self.data.setdefault("workspace", {})["root"] = None

    # -- paths --------------------------------------------------------

    @property
    def database_path(self):
        relative = self.data.get("memory", {}).get(
            "database_path", "data/aegis.db"
        )
        return self.project_root / relative

    @property
    def canonical_titles_path(self):
        relative = self.data.get("matcher", {}).get(
            "canonical_titles_path", "config/canonical_titles.json"
        )
        return self.project_root / relative

    def identity_traits(self):
        """Trait keyword map for emergent identity; {} when absent."""
        relative = self.data.get("identity", {}).get(
            "traits_path", "config/identity_traits.json"
        )
        path = self.project_root / relative

        try:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, json.JSONDecodeError):
            return {}

    # -- thresholds ---------------------------------------------------

    def threshold(self, name, default=0):
        return self.data.get("thresholds", {}).get(name, default)
