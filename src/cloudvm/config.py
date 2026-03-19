"""Configuration and path resolution for cloudvm."""

from __future__ import annotations

import os
from importlib import resources
from pathlib import Path

import yaml

from cloudvm.models import BootstrapTemplate, VMTemplate

_DEFAULT_CONFIG_DIR = Path.home() / ".config" / "vm"
_DEFAULT_STATE_DIR = Path.home() / ".local" / "state" / "vm"


def config_dir() -> Path:
    return Path(os.environ.get("VM_CONFIG_DIR", _DEFAULT_CONFIG_DIR))


def state_dir() -> Path:
    return Path(os.environ.get("VM_STATE_DIR", _DEFAULT_STATE_DIR))


def registry_path() -> Path:
    return state_dir() / "registry.json"


def notes_dir() -> Path:
    return state_dir() / "notes"


def events_dir() -> Path:
    return state_dir() / "events"


def user_templates_dir() -> Path:
    return config_dir() / "templates"


def user_bootstrap_dir() -> Path:
    return config_dir() / "bootstrap"


def _ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_state_dirs() -> None:
    _ensure_dir(state_dir())
    _ensure_dir(notes_dir())
    _ensure_dir(events_dir())


def ensure_config_dirs() -> None:
    _ensure_dir(config_dir())
    _ensure_dir(user_templates_dir())
    _ensure_dir(user_bootstrap_dir())


def _load_default_templates() -> dict[str, VMTemplate]:
    """Load bundled default templates from package data."""
    templates: dict[str, VMTemplate] = {}
    try:
        default_templates = resources.files("cloudvm") / "defaults" / "templates"
        for item in default_templates.iterdir():
            if item.name.endswith(".yaml"):
                data = yaml.safe_load(item.read_text())
                if data and "id" in data:
                    templates[data["id"]] = VMTemplate.from_dict(data)
    except (FileNotFoundError, TypeError):
        pass
    return templates


def _load_user_templates() -> dict[str, VMTemplate]:
    """Load user templates from config dir."""
    templates: dict[str, VMTemplate] = {}
    tdir = user_templates_dir()
    if not tdir.exists():
        return templates
    for f in tdir.glob("*.yaml"):
        data = yaml.safe_load(f.read_text())
        if data and "id" in data:
            templates[data["id"]] = VMTemplate.from_dict(data)
    return templates


def load_all_templates() -> dict[str, VMTemplate]:
    """Load and merge templates. User templates override defaults by id."""
    templates = _load_default_templates()
    templates.update(_load_user_templates())
    return templates


def load_template(template_id: str) -> VMTemplate | None:
    return load_all_templates().get(template_id)


def _load_default_bootstrap() -> dict[str, BootstrapTemplate]:
    """Load bundled default bootstrap templates from package data."""
    templates: dict[str, BootstrapTemplate] = {}
    try:
        default_bootstrap = resources.files("cloudvm") / "defaults" / "bootstrap"
        for item in default_bootstrap.iterdir():
            if item.name.endswith(".yaml"):
                data = yaml.safe_load(item.read_text())
                if data and "id" in data:
                    templates[data["id"]] = BootstrapTemplate.from_dict(data)
    except (FileNotFoundError, TypeError):
        pass
    return templates


def _load_user_bootstrap() -> dict[str, BootstrapTemplate]:
    """Load user bootstrap templates from config dir."""
    templates: dict[str, BootstrapTemplate] = {}
    bdir = user_bootstrap_dir()
    if not bdir.exists():
        return templates
    for f in bdir.glob("*.yaml"):
        data = yaml.safe_load(f.read_text())
        if data and "id" in data:
            templates[data["id"]] = BootstrapTemplate.from_dict(data)
    return templates


def load_all_bootstrap_templates() -> dict[str, BootstrapTemplate]:
    """Load and merge bootstrap templates. User overrides defaults by id."""
    templates = _load_default_bootstrap()
    templates.update(_load_user_bootstrap())
    return templates


def load_bootstrap_template(template_id: str) -> BootstrapTemplate | None:
    return load_all_bootstrap_templates().get(template_id)
