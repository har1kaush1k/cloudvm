"""Tests for quota normalization layer."""

import json
from unittest.mock import patch

from cloudvm.quota import (
    any_blocked,
    available_groups,
    list_quotas,
    quota_request_url,
    resolve_regions,
    search_gpu_quota,
)
from tests.conftest import GCP_REGION_QUOTAS_RESPONSE


def test_list_quotas_gcp():
    with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
        mock_run.return_value = _mock_run(json.dumps(GCP_REGION_QUOTAS_RESPONSE))
        results = list_quotas("gcp", "us-west1")

    assert len(results) == 3


def test_any_blocked():
    from cloudvm.models import QuotaResult

    results = [
        QuotaResult(
            provider="gcp", region="r", scope="s", resource="CPUS",
            limit=24, usage=4, available=20, unit="vCPUs", status="ok",
        ),
        QuotaResult(
            provider="gcp", region="r", scope="s", resource="GPUS",
            limit=1, usage=1, available=0, unit="GPUs", status="blocked",
        ),
    ]
    assert any_blocked(results)


def test_not_blocked():
    from cloudvm.models import QuotaResult

    results = [
        QuotaResult(
            provider="gcp", region="r", scope="s", resource="CPUS",
            limit=24, usage=4, available=20, unit="vCPUs", status="ok",
        ),
    ]
    assert not any_blocked(results)


def test_resolve_regions_concrete():
    """A concrete region name passes through as-is."""
    assert resolve_regions("gcp", "us-west1") == ["us-west1"]


def test_resolve_regions_na_group():
    """The 'na' group expands to US + North America GCP regions."""
    fake_regions = [
        {"name": "asia-east1"},
        {"name": "europe-west1"},
        {"name": "northamerica-northeast1"},
        {"name": "us-central1"},
        {"name": "us-west1"},
    ]
    with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
        mock_run.return_value = _mock_run(json.dumps(fake_regions))
        regions = resolve_regions("gcp", "na")

    assert "us-central1" in regions
    assert "us-west1" in regions
    assert "northamerica-northeast1" in regions
    assert "asia-east1" not in regions
    assert "europe-west1" not in regions


def test_resolve_regions_eu_group():
    fake_regions = [
        {"name": "europe-west1"},
        {"name": "europe-north1"},
        {"name": "us-east1"},
    ]
    with patch("cloudvm.providers.gcp.subprocess.run") as mock_run:
        mock_run.return_value = _mock_run(json.dumps(fake_regions))
        regions = resolve_regions("gcp", "eu")

    assert regions == ["europe-north1", "europe-west1"]


def test_quota_request_url_gcp():
    url = quota_request_url("gcp", "NVIDIA_A100_GPUS", "us-west1")
    assert "iam-admin/quotas" in url
    assert "nvidia_a100_gpus" in url
    assert "us-west1" in url


def test_quota_request_url_gcp_no_region():
    url = quota_request_url("gcp", "NVIDIA_L4_GPUS")
    assert "nvidia_l4_gpus" in url
    assert "location" not in url


def test_quota_request_url_aws():
    url = quota_request_url("aws", "some-metric", "us-east-1")
    assert "servicequotas" in url
    assert "us-east-1" in url


def test_available_groups():
    groups = available_groups()
    assert "na" in groups
    assert "eu" in groups
    assert "apac" in groups


def test_search_gpu_quota_categorizes():
    """search_gpu_quota should categorize results into available/at_capacity/request_quota."""
    # Region with L4 available
    region_with_quota = {
        "name": "us-west1",
        "quotas": [
            {"metric": "NVIDIA_L4_GPUS", "limit": 4.0, "usage": 1.0},
            {"metric": "CPUS", "limit": 24.0, "usage": 4.0},
        ],
    }
    # Region with L4 at limit=0 (needs request)
    region_no_quota = {
        "name": "us-east1",
        "quotas": [
            {"metric": "NVIDIA_L4_GPUS", "limit": 0.0, "usage": 0.0},
        ],
    }
    # Region with L4 fully used
    region_full = {
        "name": "us-central1",
        "quotas": [
            {"metric": "NVIDIA_L4_GPUS", "limit": 2.0, "usage": 2.0},
        ],
    }
    fake_regions = [{"name": "us-west1"}, {"name": "us-east1"}, {"name": "us-central1"}]

    def mock_subprocess(*args, **kwargs):
        cmd = args[0]
        cmd_str = " ".join(cmd)
        if "regions list" in cmd_str:
            return _mock_run(json.dumps(fake_regions))
        if "us-west1" in cmd_str:
            return _mock_run(json.dumps(region_with_quota))
        if "us-east1" in cmd_str:
            return _mock_run(json.dumps(region_no_quota))
        if "us-central1" in cmd_str:
            return _mock_run(json.dumps(region_full))
        return _mock_run("{}")

    with patch("cloudvm.providers.gcp.subprocess.run", side_effect=mock_subprocess):
        result = search_gpu_quota("l4", providers=["gcp"], count=1)

    assert len(result.available) == 1
    assert result.available[0].region == "us-west1"
    assert result.available[0].available == 3.0

    assert len(result.request_quota) == 1
    assert result.request_quota[0].region == "us-east1"

    assert len(result.at_capacity) == 1
    assert result.at_capacity[0].region == "us-central1"


def test_search_gpu_quota_count_filter():
    """When count=2, a region with only 1 available should be at_capacity."""
    region_data = {
        "name": "us-west1",
        "quotas": [
            {"metric": "NVIDIA_A100_GPUS", "limit": 4.0, "usage": 3.0},
        ],
    }
    fake_regions = [{"name": "us-west1"}]

    def mock_subprocess(*args, **kwargs):
        cmd_str = " ".join(args[0])
        if "regions list" in cmd_str:
            return _mock_run(json.dumps(fake_regions))
        return _mock_run(json.dumps(region_data))

    with patch("cloudvm.providers.gcp.subprocess.run", side_effect=mock_subprocess):
        result = search_gpu_quota("a100", providers=["gcp"], count=2)

    assert len(result.available) == 0
    assert len(result.at_capacity) == 1


def _mock_run(stdout, returncode=0):
    import subprocess

    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")
