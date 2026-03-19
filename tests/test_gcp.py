"""Tests for GCP provider with stubbed subprocess."""

import copy
import json
import subprocess
from unittest.mock import patch

import pytest

from cloudvm.providers.gcp import GCPError, GCPProvider, _parse_instance_info
from tests.conftest import GCP_DESCRIBE_RESPONSE, GCP_REGION_QUOTAS_RESPONSE


class TestParseInstanceInfo:
    def test_full_response(self):
        info = _parse_instance_info(GCP_DESCRIBE_RESPONSE)
        assert info["status"] == "RUNNING"
        assert info["public_ip"] == "1.2.3.4"
        assert info["private_ip"] == "10.0.0.2"
        assert info["machine_type"] == "g2-standard-4"
        assert info["gpu_type"] == "nvidia-l4"
        assert info["gpu_count"] == 1
        assert info["zone"] == "us-west1-a"

    def test_no_gpu(self):
        data = {**GCP_DESCRIBE_RESPONSE, "guestAccelerators": []}
        info = _parse_instance_info(data)
        assert "gpu_type" not in info

    def test_no_public_ip(self):
        data = {
            **GCP_DESCRIBE_RESPONSE,
            "networkInterfaces": [{"networkIP": "10.0.0.2", "accessConfigs": []}],
        }
        info = _parse_instance_info(data)
        assert "public_ip" not in info
        assert info["private_ip"] == "10.0.0.2"


class TestGCPProvider:
    def _mock_run(self, stdout: str, returncode: int = 0):
        return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")

    def test_describe(self, sample_instance):
        provider = GCPProvider()
        with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
            mock_run.return_value = self._mock_run(json.dumps(GCP_DESCRIBE_RESPONSE))
            result = provider.describe(sample_instance)

        assert result.status == "RUNNING"
        assert result.public_ip == "1.2.3.4"
        assert result.last_sync_at is not None

    def test_describe_not_found(self, sample_instance):
        provider = GCPProvider()
        with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
            mock_run.return_value = self._mock_run("", returncode=1)
            with pytest.raises(GCPError):
                provider.describe(sample_instance)

    def test_start(self, sample_instance):
        provider = GCPProvider()
        sample_instance.status = "STOPPED"
        with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
            # First call: start (no json), second call: describe (json)
            mock_run.side_effect = [
                self._mock_run("Starting..."),
                self._mock_run(json.dumps(GCP_DESCRIBE_RESPONSE)),
            ]
            result = provider.start(sample_instance)

        assert result.status == "RUNNING"

    def test_stop(self, sample_instance):
        provider = GCPProvider()
        stopped_response = copy.deepcopy(GCP_DESCRIBE_RESPONSE)
        stopped_response["status"] = "TERMINATED"
        stopped_response["networkInterfaces"][0]["accessConfigs"] = []
        with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
            mock_run.side_effect = [
                self._mock_run("Stopping..."),
                self._mock_run(json.dumps(stopped_response)),
            ]
            result = provider.stop(sample_instance)

        assert result.status == "TERMINATED"

    def test_import_instance(self):
        provider = GCPProvider()
        with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
            mock_run.return_value = self._mock_run(json.dumps(GCP_DESCRIBE_RESPONSE))
            result = provider.import_instance(
                instance_name="test-vm",
                zone="us-west1-a",
                project="test-project",
                ssh_alias="myvm",
                purpose="testing",
            )

        assert result.name == "test-vm"
        assert result.provider == "gcp"
        assert result.public_ip == "1.2.3.4"
        assert result.ssh_alias == "myvm"

    def test_list_quotas(self):
        provider = GCPProvider()
        with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
            mock_run.return_value = self._mock_run(json.dumps(GCP_REGION_QUOTAS_RESPONSE))
            results = provider.list_quotas("us-west1")

        assert len(results) == 3
        cpus = next(r for r in results if r.resource == "CPUS")
        assert cpus.limit == 24.0
        assert cpus.usage == 4.0
        assert cpus.available == 20.0
        assert cpus.status == "ok"

    def test_check_quota_ok(self, sample_template):
        provider = GCPProvider()
        with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
            mock_run.return_value = self._mock_run(json.dumps(GCP_REGION_QUOTAS_RESPONSE))
            results = provider.check_quota(sample_template)

        gpu_result = next(r for r in results if "GPU" in r.resource)
        assert gpu_result.status == "ok"

    def test_check_quota_blocked(self, sample_template):
        provider = GCPProvider()
        blocked_response = {
            **GCP_REGION_QUOTAS_RESPONSE,
            "quotas": [
                {"metric": "CPUS", "limit": 24.0, "usage": 4.0},
                {"metric": "NVIDIA_L4_GPUS", "limit": 1.0, "usage": 1.0},
            ],
        }
        with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
            mock_run.return_value = self._mock_run(json.dumps(blocked_response))
            results = provider.check_quota(sample_template)

        gpu_result = next(r for r in results if "GPU" in r.resource)
        assert gpu_result.status == "blocked"

    def test_render_ssh_target_with_alias(self, sample_instance):
        provider = GCPProvider()
        sample_instance.ssh_alias = "myvm"
        assert provider.render_ssh_target(sample_instance) == "myvm"

    def test_render_ssh_target_with_user(self, sample_instance):
        provider = GCPProvider()
        sample_instance.ssh_alias = None
        assert provider.render_ssh_target(sample_instance) == "testuser@1.2.3.4"

    def test_validate_template_wrong_provider(self, sample_template):
        provider = GCPProvider()
        sample_template.provider = "aws"
        with pytest.raises(ValueError, match="expected 'gcp'"):
            provider.validate_template(sample_template)

    def test_provision(self, sample_template):
        provider = GCPProvider()
        create_response = [GCP_DESCRIBE_RESPONSE]
        with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
            mock_run.return_value = self._mock_run(json.dumps(create_response))
            result = provider.provision(sample_template, "new-vm", "dev work")

        assert result.name == "new-vm"
        assert result.purpose == "dev work"
        assert result.status == "RUNNING"
