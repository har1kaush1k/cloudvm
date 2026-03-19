"""Tests for registry CRUD and atomic writes."""

import json

from cloudvm.models import InstanceRecord
from cloudvm.registry import (
    accumulate_running_time,
    get_instance,
    load_registry,
    log_event,
    remove_instance,
    save_registry,
    upsert_instance,
)


def test_empty_registry(tmp_state_dir):
    instances = load_registry()
    assert instances == {}


def test_upsert_and_get(tmp_state_dir, sample_instance):
    upsert_instance(sample_instance)
    loaded = get_instance("test-vm")
    assert loaded is not None
    assert loaded.name == "test-vm"
    assert loaded.provider == "gcp"


def test_save_and_load_roundtrip(tmp_state_dir, sample_instance):
    instances = {"test-vm": sample_instance}
    save_registry(instances)
    loaded = load_registry()
    assert "test-vm" in loaded
    assert loaded["test-vm"].gpu_type == "nvidia-l4"


def test_remove_instance(tmp_state_dir, sample_instance):
    upsert_instance(sample_instance)
    assert remove_instance("test-vm")
    assert get_instance("test-vm") is None


def test_remove_nonexistent(tmp_state_dir):
    assert not remove_instance("nonexistent")


def test_atomic_write_creates_valid_json(tmp_state_dir, sample_instance):
    upsert_instance(sample_instance)
    registry_path = tmp_state_dir / "registry.json"
    assert registry_path.exists()
    data = json.loads(registry_path.read_text())
    assert "instances" in data
    assert "test-vm" in data["instances"]


def test_accumulate_running_time():
    inst = InstanceRecord(
        name="x",
        provider="gcp",
        project_or_account="p",
        region="r",
        zone="z",
        machine_type="m",
        status="RUNNING",
        last_started_at="2026-01-01T00:00:00+00:00",
        running_time_hours=10.0,
    )
    accumulate_running_time(inst)
    assert inst.running_time_hours > 10.0
    assert inst.last_started_at is None  # cleared after accumulation


def test_accumulate_running_time_not_running():
    inst = InstanceRecord(
        name="x",
        provider="gcp",
        project_or_account="p",
        region="r",
        zone="z",
        machine_type="m",
        status="STOPPED",
        running_time_hours=5.0,
    )
    accumulate_running_time(inst)
    assert inst.running_time_hours == 5.0  # unchanged


def test_log_event(tmp_state_dir):
    log_event("test-vm", "started", status_before="STOPPED", status_after="RUNNING")
    event_file = tmp_state_dir / "events" / "test-vm.jsonl"
    assert event_file.exists()
    line = event_file.read_text().strip()
    event = json.loads(line)
    assert event["event_type"] == "started"
    assert event["status_after"] == "RUNNING"
