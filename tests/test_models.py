"""Tests for cloudvm data models."""

from cloudvm.models import BootstrapTemplate, EventRecord, InstanceRecord, QuotaResult, VMTemplate


class TestInstanceRecord:
    def test_to_dict_strips_none(self):
        inst = InstanceRecord(
            name="test",
            provider="gcp",
            project_or_account="proj",
            region="us-west1",
            zone="us-west1-a",
            machine_type="n1-standard-1",
        )
        d = inst.to_dict()
        assert "gpu_type" not in d
        assert "public_ip" not in d
        assert d["name"] == "test"

    def test_from_dict_ignores_unknown_fields(self):
        data = {
            "name": "test",
            "provider": "gcp",
            "project_or_account": "proj",
            "region": "us-west1",
            "zone": "us-west1-a",
            "machine_type": "n1-standard-1",
            "unknown_field": "should be ignored",
        }
        inst = InstanceRecord.from_dict(data)
        assert inst.name == "test"
        assert not hasattr(inst, "unknown_field") or "unknown_field" not in inst.__dict__

    def test_roundtrip(self, sample_instance):
        d = sample_instance.to_dict()
        restored = InstanceRecord.from_dict(d)
        assert restored.name == sample_instance.name
        assert restored.gpu_type == sample_instance.gpu_type
        assert restored.running_time_hours == sample_instance.running_time_hours

    def test_defaults(self):
        inst = InstanceRecord(
            name="x", provider="gcp", project_or_account="p", region="r", zone="z", machine_type="m"
        )
        assert inst.status == "UNKNOWN"
        assert inst.gpu_count == 0
        assert inst.running_time_hours == 0.0


class TestVMTemplate:
    def test_from_dict(self):
        data = {
            "id": "t1",
            "provider": "gcp",
            "project_or_account": "proj",
            "region": "us-west1",
            "zone": "us-west1-a",
            "machine_type": "g2-standard-4",
            "gpu_type": "nvidia-l4",
            "gpu_count": 1,
        }
        t = VMTemplate.from_dict(data)
        assert t.id == "t1"
        assert t.gpu_count == 1
        assert t.disk_gb == 200  # default

    def test_to_dict_strips_empty_labels(self):
        t = VMTemplate(id="t", provider="gcp", project_or_account="p", region="r", zone="z", machine_type="m")
        d = t.to_dict()
        assert "labels" not in d


class TestQuotaResult:
    def test_to_dict(self):
        q = QuotaResult(
            provider="gcp", region="us-west1", scope="region", resource="CPUS",
            limit=24, usage=4, available=20, unit="vCPUs", status="ok",
        )
        d = q.to_dict()
        assert d["available"] == 20
        assert "reason" not in d


class TestEventRecord:
    def test_roundtrip(self):
        e = EventRecord(timestamp="2026-01-01T00:00:00Z", instance_name="test", event_type="started")
        d = e.to_dict()
        assert "status_before" not in d
        restored = EventRecord.from_dict(d)
        assert restored.event_type == "started"


class TestBootstrapTemplate:
    def test_from_dict(self):
        data = {
            "id": "cuda-dev",
            "description": "CUDA setup",
            "commands": ["apt install -y build-essential"],
        }
        b = BootstrapTemplate.from_dict(data)
        assert b.id == "cuda-dev"
        assert len(b.commands) == 1
