"""Tests for bootstrap template loading and execution."""


from cloudvm.bootstrap import list_bootstrap_templates, show_bootstrap


def test_list_bootstrap_templates():
    templates = list_bootstrap_templates()
    assert "cuda-dev" in templates


def test_show_bootstrap_by_id():
    template = show_bootstrap("cuda-dev")
    assert template is not None
    assert template.id == "cuda-dev"


def test_show_bootstrap_not_found():
    template = show_bootstrap("nonexistent")
    assert template is None


def test_show_bootstrap_via_instance(tmp_state_dir, sample_instance):
    from cloudvm.registry import upsert_instance

    sample_instance.bootstrap_template_id = "cuda-dev"
    upsert_instance(sample_instance)

    template = show_bootstrap("test-vm")
    assert template is not None
    assert template.id == "cuda-dev"
