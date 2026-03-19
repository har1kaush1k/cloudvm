"""Quota normalization layer for cloudvm."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from cloudvm.models import QuotaResult, VMTemplate
from cloudvm.providers import get_provider

# Region group aliases → prefix patterns per provider.
# Prefixes are matched against the start of region names.
REGION_GROUPS: dict[str, dict[str, list[str]]] = {
    "na": {
        "gcp": ["us-", "northamerica-"],
        "aws": ["us-", "ca-"],
        "azure": ["eastus", "westus", "centralus", "northcentralus", "southcentralus", "canada"],
    },
    "eu": {
        "gcp": ["europe-"],
        "aws": ["eu-"],
        "azure": ["northeurope", "westeurope", "uk", "france", "germany", "switzerland", "norway", "sweden", "poland"],
    },
    "apac": {
        "gcp": ["asia-", "australia-"],
        "aws": ["ap-"],
        "azure": ["eastasia", "southeastasia", "japan", "korea", "australia", "india", "centralindia"],
    },
    "sa": {
        "gcp": ["southamerica-"],
        "aws": ["sa-"],
        "azure": ["brazil"],
    },
    "me": {
        "gcp": ["me-"],
        "aws": ["me-"],
        "azure": ["uae", "qatar"],
    },
}

# Maps user-friendly GPU names to provider-specific quota metric names.
GPU_METRICS: dict[str, dict[str, list[str]]] = {
    # --- High-end / training ---
    # GCP newer GPUs use Cloud Quotas API metrics (COMMITTED_NVIDIA_*_GPUS)
    # which are fetched from the serviceusage API, not `gcloud compute regions describe`.
    "h100": {
        "gcp": ["COMMITTED_NVIDIA_H100_GPUS", "COMMITTED_NVIDIA_H100_MEGA_GPUS"],
        "aws": ["Running On-Demand P Instances"],  # p5.48xlarge
        "azure": ["standardNDHv5Family"],
    },
    "h100-mega": {
        "gcp": ["COMMITTED_NVIDIA_H100_MEGA_GPUS"],
        "aws": [],
        "azure": [],
    },
    "h200": {
        "gcp": ["COMMITTED_NVIDIA_H200_GPUS"],
        "aws": [],
        "azure": [],
    },
    "b200": {
        "gcp": ["COMMITTED_NVIDIA_B200_GPUS"],
        "aws": [],
        "azure": [],
    },
    "gb200": {
        "gcp": ["COMMITTED_NVIDIA_GB200_GPUS"],
        "aws": [],
        "azure": [],
    },
    "gb300": {
        "gcp": ["COMMITTED_NVIDIA_GB300_GPUS"],
        "aws": [],
        "azure": [],
    },
    "a100": {
        "gcp": ["NVIDIA_A100_GPUS", "NVIDIA_A100_80GB_GPUS"],
        "aws": ["Running On-Demand P Instances"],  # p4d/p4de
        "azure": ["standardNDAMSv4Family", "standardNDASv4_A100Family"],
    },
    "a100-80gb": {
        "gcp": ["NVIDIA_A100_80GB_GPUS"],
        "aws": ["Running On-Demand P Instances"],  # p4de.24xlarge
        "azure": ["standardNDASv4_A100Family"],
    },
    # --- Mid-range / inference ---
    "l4": {
        "gcp": ["NVIDIA_L4_GPUS"],
        "aws": ["Running On-Demand G and VT Instances"],  # g6.xlarge
        "azure": [],
    },
    "l40s": {
        "gcp": ["NVIDIA_L40S_GPUS"],
        "aws": [],
        "azure": [],
    },
    "a10g": {
        "gcp": [],
        "aws": ["Running On-Demand G and VT Instances"],  # g5.xlarge
        "azure": ["standardNVadsA10v5Family"],
    },
    # --- Budget / older ---
    "t4": {
        "gcp": ["NVIDIA_T4_GPUS"],
        "aws": ["Running On-Demand G and VT Instances"],  # g4dn
        "azure": ["standardNCSv3Family"],
    },
    "v100": {
        "gcp": ["NVIDIA_V100_GPUS"],
        "aws": ["Running On-Demand P Instances"],  # p3
        "azure": ["standardNCv3Family"],
    },
    "p100": {
        "gcp": ["NVIDIA_P100_GPUS"],
        "aws": ["Running On-Demand P Instances"],  # p2
        "azure": ["standardNCv2Family"],
    },
    "k80": {
        "gcp": ["NVIDIA_K80_GPUS"],
        "aws": ["Running On-Demand P Instances"],
        "azure": ["standardNCFamily"],
    },
    # --- Google TPUs (GCP only) ---
    "tpu-v4": {
        "gcp": ["TPUS_PER_TPU_FAMILY"],
        "aws": [],
        "azure": [],
    },
    "tpu-v5e": {
        "gcp": ["TPU_V5_LITE_PODSLICE_CHIPS"],
        "aws": [],
        "azure": [],
    },
    "tpu-v5p": {
        "gcp": ["TPU_V5P_CHIPS"],
        "aws": [],
        "azure": [],
    },
    "tpu-v6e": {
        "gcp": ["TPU_V6E_CHIPS"],
        "aws": [],
        "azure": [],
    },
    # --- AWS custom silicon ---
    "trainium": {
        "gcp": [],
        "aws": ["Running On-Demand Trn Instances"],  # trn1/trn2
        "azure": [],
    },
    "inferentia": {
        "gcp": [],
        "aws": ["Running On-Demand Inf Instances"],  # inf2
        "azure": [],
    },
}

# Quota request console base URLs per provider.
QUOTA_REQUEST_URLS: dict[str, str] = {
    "gcp": "https://console.cloud.google.com/iam-admin/quotas",
    "aws": "https://console.aws.amazon.com/servicequotas/home/services/ec2/quotas",
    "azure": "https://portal.azure.com/#view/Microsoft_Azure_Capacity/QuotaMenuBlade",
}


def quota_request_url(provider: str, metric: str, region: str | None = None) -> str:
    """Build a deep-link URL to the provider's quota request page, pre-filtered.

    GCP: filters by compute.googleapis.com/<metric_lowercase> and region.
    AWS: filters by region.
    Azure: generic link (no deep-link support for specific quotas).
    """
    base = QUOTA_REQUEST_URLS.get(provider, "")
    if not base:
        return ""

    if provider == "gcp":
        # GCP metric in URL format: compute.googleapis.com/nvidia_a100_gpus
        metric_path = f"compute.googleapis.com%2F{metric.lower()}"
        url = f"{base}?metric={metric_path}"
        if region:
            url += f"&location={region}"
        return url

    if provider == "aws":
        if region:
            return f"{base}?region={region}"
        return base

    return base

ALL_PROVIDERS = ["gcp", "aws", "azure"]


def _gpu_metrics_for(gpu_name: str, provider_name: str) -> list[str]:
    """Return the quota metric names that match a user-supplied GPU name for a provider."""
    key = gpu_name.lower().replace("nvidia-", "").replace("nvidia_", "").replace("tesla-", "")
    if key in GPU_METRICS:
        return GPU_METRICS[key].get(provider_name, [])
    matches = []
    for pattern_key, provider_metrics in GPU_METRICS.items():
        if key in pattern_key or pattern_key in key:
            matches.extend(provider_metrics.get(provider_name, []))
    return matches


@dataclass
class GPUSearchResult:
    """Result of searching for GPU availability across providers and regions."""

    gpu_name: str
    available: list[QuotaResult] = field(default_factory=list)
    request_quota: list[QuotaResult] = field(default_factory=list)
    at_capacity: list[QuotaResult] = field(default_factory=list)
    not_found: list[str] = field(default_factory=list)


def _classify_region_quotas(
    gpu_quotas: list[QuotaResult],
    provider_name: str,
    region: str,
    count: int,
    result: GPUSearchResult,
) -> None:
    """Classify GPU quota results for a single region into the result buckets."""
    for q in gpu_quotas:
        q_result = QuotaResult(
            provider=q.provider,
            region=q.region,
            scope=q.scope,
            resource=q.resource,
            limit=q.limit,
            usage=q.usage,
            available=q.available,
            unit="GPUs",
            status=q.status,
        )
        if q.limit == 0:
            q_result.status = "blocked"
            q_result.reason = "No quota — request needed"
            result.request_quota.append(q_result)
        elif q.available >= count:
            q_result.status = "ok"
            result.available.append(q_result)
        else:
            q_result.status = "blocked"
            q_result.reason = f"{q.usage:.0f}/{q.limit:.0f} used, need {count}"
            result.at_capacity.append(q_result)


def _query_region(
    provider: object, provider_name: str, region: str, metrics: list[str],
) -> tuple[str, str, list[QuotaResult]]:
    """Query a single region's quota. Returns (provider_name, region, matching_gpu_quotas)."""
    try:
        all_quotas = provider.list_quotas(region)  # type: ignore[union-attr]
    except Exception:
        return (provider_name, region, [])
    gpu_quotas = [q for q in all_quotas if q.resource in metrics]
    return (provider_name, region, gpu_quotas)


def search_gpu_quota(
    gpu_name: str,
    providers: list[str] | None = None,
    region_filter: str | None = None,
    count: int = 1,
    on_progress: Callable[[int, int], None] | None = None,
) -> GPUSearchResult:
    """Search for GPU quota across providers and regions.

    Args:
        on_progress: Optional callback(completed, total) for progress updates.

    Returns results categorized by availability.
    """
    result = GPUSearchResult(gpu_name=gpu_name)
    target_providers = providers or ALL_PROVIDERS

    # Build list of (provider_instance, provider_name, region, metrics) jobs
    # Reuse provider instances so caches (like GCP Cloud Quotas) persist.
    jobs: list[tuple[object, str, str, list[str]]] = []
    for provider_name in target_providers:
        metrics = _gpu_metrics_for(gpu_name, provider_name)
        if not metrics:
            continue

        provider = get_provider(provider_name)

        if region_filter:
            regions = resolve_regions(provider_name, region_filter)
        else:
            if hasattr(provider, "list_regions"):
                regions = provider.list_regions()
            else:
                continue

        for region in regions:
            jobs.append((provider, provider_name, region, metrics))

    if not jobs:
        return result

    total = len(jobs)
    completed = 0

    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = {
            pool.submit(_query_region, prov, prov_name, reg, mets): (prov_name, reg)
            for prov, prov_name, reg, mets in jobs
        }
        for future in as_completed(futures):
            completed += 1
            if on_progress:
                on_progress(completed, total)

            provider_name, region, gpu_quotas = future.result()
            if not gpu_quotas:
                result.not_found.append(f"{provider_name}:{region}")
            else:
                _classify_region_quotas(gpu_quotas, provider_name, region, count, result)

    result.available.sort(key=lambda q: q.available, reverse=True)
    return result


def resolve_regions(provider_name: str, region_input: str) -> list[str]:
    """Resolve a region input to a list of concrete regions."""
    group_key = region_input.lower()
    if group_key not in REGION_GROUPS:
        return [region_input]

    prefixes = REGION_GROUPS[group_key].get(provider_name, [])
    if not prefixes:
        return [region_input]

    provider = get_provider(provider_name)
    if hasattr(provider, "list_regions"):
        all_regions = provider.list_regions()
    else:
        return []

    return [r for r in all_regions if any(r.startswith(p) for p in prefixes)]


def available_groups() -> list[str]:
    return sorted(REGION_GROUPS.keys())


def list_quotas(provider_name: str, region: str | None = None) -> list[QuotaResult]:
    provider = get_provider(provider_name)
    return provider.list_quotas(region)


def check_quota(template: VMTemplate, region: str | None = None) -> list[QuotaResult]:
    provider = get_provider(template.provider)
    return provider.check_quota(template, region)


def any_blocked(results: list[QuotaResult]) -> bool:
    return any(r.status == "blocked" for r in results)
