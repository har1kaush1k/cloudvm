"""Tests for config and path resolution."""


import yaml

from cloudvm.config import (
    config_dir,
    load_all_bootstrap_templates,
    load_all_templates,
    load_template,
    state_dir,
)


def test_env_override_state_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("VM_STATE_DIR", str(tmp_path / "custom"))
    assert state_dir() == tmp_path / "custom"


def test_env_override_config_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("VM_CONFIG_DIR", str(tmp_path / "custom"))
    assert config_dir() == tmp_path / "custom"


def test_load_default_templates():
    """Default templates should be loadable from package data."""
    templates = load_all_templates()
    assert "gcp-l4-dev" in templates
    assert templates["gcp-l4-dev"].provider == "gcp"
    assert templates["gcp-l4-dev"].gpu_type == "nvidia-l4"


def test_user_template_overrides_default(tmp_config_dir):
    """User template with same ID should override default."""
    user_template = {
        "id": "gcp-l4-dev",
        "provider": "gcp",
        "project_or_account": "custom-project",
        "region": "us-east1",
        "zone": "us-east1-b",
        "machine_type": "g2-standard-8",
        "gpu_type": "nvidia-l4",
        "gpu_count": 2,
    }
    template_path = tmp_config_dir / "templates" / "gcp-l4-dev.yaml"
    template_path.write_text(yaml.dump(user_template))

    templates = load_all_templates()
    assert templates["gcp-l4-dev"].project_or_account == "custom-project"
    assert templates["gcp-l4-dev"].gpu_count == 2


def test_load_template_by_id():
    t = load_template("gcp-l4-dev")
    assert t is not None
    assert t.id == "gcp-l4-dev"


def test_load_template_missing():
    t = load_template("nonexistent")
    assert t is None


def test_load_default_bootstrap_templates():
    templates = load_all_bootstrap_templates()
    assert "cuda-dev" in templates
    assert len(templates["cuda-dev"].commands) > 0
