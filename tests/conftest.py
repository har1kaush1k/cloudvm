"""Shared fixtures for cloudvm tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cloudvm.models import InstanceRecord, VMTemplate


@pytest.fixture
def tmp_state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    state = tmp_path / "state"
    state.mkdir()
    (state / "notes").mkdir()
    (state / "events").mkdir()
    monkeypatch.setenv("VM_STATE_DIR", str(state))
    return state


@pytest.fixture
def tmp_config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    config = tmp_path / "config"
    config.mkdir()
    (config / "templates").mkdir()
    (config / "bootstrap").mkdir()
    monkeypatch.setenv("VM_CONFIG_DIR", str(config))
    return config


@pytest.fixture
def sample_instance() -> InstanceRecord:
    return InstanceRecord(
        name="test-vm",
        provider="gcp",
        project_or_account="test-project",
        region="us-west1",
        zone="us-west1-a",
        machine_type="g2-standard-4",
        gpu_type="nvidia-l4",
        gpu_count=1,
        status="RUNNING",
        public_ip="1.2.3.4",
        ssh_user="testuser",
        purpose="testing",
        last_started_at="2026-01-01T00:00:00+00:00",
    )


@pytest.fixture
def sample_template() -> VMTemplate:
    return VMTemplate(
        id="test-template",
        provider="gcp",
        project_or_account="test-project",
        region="us-west1",
        zone="us-west1-a",
        machine_type="g2-standard-4",
        gpu_type="nvidia-l4",
        gpu_count=1,
        image_family="pytorch-latest-gpu",
        disk_gb=200,
        disk_type="pd-balanced",
    )


@pytest.fixture
def populated_registry(tmp_state_dir: Path, sample_instance: InstanceRecord) -> Path:
    registry = tmp_state_dir / "registry.json"
    data = {"instances": {sample_instance.name: sample_instance.to_dict()}}
    registry.write_text(json.dumps(data))
    return tmp_state_dir


GCP_DESCRIBE_RESPONSE = {
    "name": "test-vm",
    "status": "RUNNING",
    "zone": "https://www.googleapis.com/compute/v1/projects/test-project/zones/us-west1-a",
    "machineType": "https://www.googleapis.com/compute/v1/projects/test-project/zones/us-west1-a/machineTypes/g2-standard-4",
    "networkInterfaces": [
        {
            "networkIP": "10.0.0.2",
            "accessConfigs": [{"natIP": "1.2.3.4"}],
        }
    ],
    "guestAccelerators": [
        {
            "acceleratorType": "https://www.googleapis.com/compute/v1/projects/test-project/zones/us-west1-a/acceleratorTypes/nvidia-l4",
            "acceleratorCount": 1,
        }
    ],
}

GCP_REGION_QUOTAS_RESPONSE = {
    "name": "us-west1",
    "quotas": [
        {"metric": "CPUS", "limit": 24.0, "usage": 4.0},
        {"metric": "NVIDIA_L4_GPUS", "limit": 4.0, "usage": 1.0},
        {"metric": "DISKS_TOTAL_GB", "limit": 10240.0, "usage": 200.0},
    ],
}
