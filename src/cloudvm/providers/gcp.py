"""GCP provider implementation using gcloud CLI with --format json."""

from __future__ import annotations

import json
import subprocess
import threading
import urllib.request

from cloudvm.models import InstanceRecord, QuotaResult, VMTemplate, _now_iso


class GCPError(Exception):
    pass


def _run_gcloud(*args: str, check: bool = True) -> dict | list | None:
    """Run a gcloud command with --format json and return parsed output."""
    cmd = ["gcloud", *args, "--format", "json"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise GCPError(f"gcloud failed: {result.stderr.strip()}")
    if not result.stdout.strip():
        return None
    return json.loads(result.stdout)


def _run_gcloud_no_json(*args: str) -> subprocess.CompletedProcess[str]:
    """Run a gcloud command without --format json (for start/stop which don't return JSON)."""
    cmd = ["gcloud", *args]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise GCPError(f"gcloud failed: {result.stderr.strip()}")
    return result


def _get_access_token() -> str | None:
    """Get a gcloud access token for REST API calls."""
    result = subprocess.run(
        ["gcloud", "auth", "print-access-token"], capture_output=True, text=True
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _get_default_project() -> str | None:
    """Get the default gcloud project."""
    result = subprocess.run(
        ["gcloud", "config", "get-value", "project"], capture_output=True, text=True
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _fetch_cloud_quotas_all_regions(project: str) -> dict[str, list[dict]]:
    """Fetch ALL GPU quotas from the Cloud Quotas API in a single call.

    Returns a dict of region → list of quota dicts.
    Covers newer GPUs (H100, H100 Mega, H200, B200, GB200, GB300)
    that don't appear in `gcloud compute regions describe`.
    """
    token = _get_access_token()
    if not token:
        return {}

    url = (
        f"https://serviceusage.googleapis.com/v1beta1/projects/{project}"
        f"/services/compute.googleapis.com/consumerQuotaMetrics"
    )
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
    except Exception:
        return {}

    by_region: dict[str, list[dict]] = {}
    for metric_info in data.get("metrics", []):
        metric_name = metric_info.get("metric", "")
        display_name = metric_info.get("displayName", "")

        if "nvidia" not in metric_name.lower() and "gpu" not in metric_name.lower():
            continue

        short_metric = metric_name.split("/")[-1].upper() if "/" in metric_name else metric_name

        for limit_info in metric_info.get("consumerQuotaLimits", []):
            for bucket in limit_info.get("quotaBuckets", []):
                dims = bucket.get("dimensions", {})
                bucket_region = dims.get("region", "")
                if not bucket_region:
                    continue

                effective_limit = int(bucket.get("effectiveLimit", 0))
                entry = {
                    "metric": short_metric,
                    "display_name": display_name,
                    "limit": float(effective_limit),
                    "usage": 0.0,
                }
                by_region.setdefault(bucket_region, []).append(entry)

    return by_region


def _parse_instance_info(data: dict) -> dict:
    """Extract relevant fields from gcloud compute instances describe output."""
    info: dict = {}

    info["status"] = data.get("status", "UNKNOWN")

    # Public IP
    networks = data.get("networkInterfaces", [])
    if networks:
        access_configs = networks[0].get("accessConfigs", [])
        if access_configs:
            info["public_ip"] = access_configs[0].get("natIP")
        info["private_ip"] = networks[0].get("networkIP")

    # Machine type — extract suffix from full URL
    mt = data.get("machineType", "")
    if "/" in mt:
        info["machine_type"] = mt.rsplit("/", 1)[-1]
    else:
        info["machine_type"] = mt

    # GPU
    accelerators = data.get("guestAccelerators", [])
    if accelerators:
        accel_type = accelerators[0].get("acceleratorType", "")
        if "/" in accel_type:
            accel_type = accel_type.rsplit("/", 1)[-1]
        info["gpu_type"] = accel_type
        info["gpu_count"] = accelerators[0].get("acceleratorCount", 1)

    # Zone — extract suffix
    zone = data.get("zone", "")
    if "/" in zone:
        info["zone"] = zone.rsplit("/", 1)[-1]
    else:
        info["zone"] = zone

    return info


class GCPProvider:
    def __init__(self) -> None:
        self._cloud_quotas_cache: dict[str, list[dict]] | None = None
        self._cloud_quotas_lock = threading.Lock()

    def _get_cloud_quotas(self) -> dict[str, list[dict]]:
        """Get Cloud Quotas data, fetching once and caching for reuse across regions."""
        with self._cloud_quotas_lock:
            if self._cloud_quotas_cache is not None:
                return self._cloud_quotas_cache
            proj = _get_default_project()
            if not proj:
                self._cloud_quotas_cache = {}
                return self._cloud_quotas_cache
            self._cloud_quotas_cache = _fetch_cloud_quotas_all_regions(proj)
            return self._cloud_quotas_cache

    def validate_template(self, template: VMTemplate) -> None:
        if template.provider != "gcp":
            raise ValueError(f"Template provider is '{template.provider}', expected 'gcp'")
        if not template.zone:
            raise ValueError("Template must specify a zone")
        if not template.machine_type:
            raise ValueError("Template must specify a machine_type")

    def provision(self, template: VMTemplate, name: str, purpose: str | None) -> InstanceRecord:
        self.validate_template(template)

        args = [
            "compute",
            "instances",
            "create",
            name,
            "--zone",
            template.zone,
            "--machine-type",
            template.machine_type,
            "--project",
            template.project_or_account,
        ]

        if template.image_family:
            args.extend(["--image-family", template.image_family, "--image-project", "deeplearning-platform-release"])

        args.extend(["--boot-disk-size", f"{template.disk_gb}GB", "--boot-disk-type", template.disk_type])

        if template.gpu_type and template.gpu_count > 0:
            args.extend([
                "--accelerator",
                f"type={template.gpu_type},count={template.gpu_count}",
                "--maintenance-policy",
                "TERMINATE",
            ])

        if template.labels:
            labels_str = ",".join(f"{k}={v}" for k, v in template.labels.items())
            args.extend(["--labels", labels_str])

        data = _run_gcloud(*args)
        instance_data = data[0] if isinstance(data, list) else data

        info = _parse_instance_info(instance_data)
        region = template.zone.rsplit("-", 1)[0]

        return InstanceRecord(
            name=name,
            provider="gcp",
            project_or_account=template.project_or_account,
            region=region,
            zone=info.get("zone", template.zone),
            machine_type=info.get("machine_type", template.machine_type),
            gpu_type=info.get("gpu_type", template.gpu_type),
            gpu_count=info.get("gpu_count", template.gpu_count),
            status=info.get("status", "RUNNING"),
            public_ip=info.get("public_ip"),
            private_ip=info.get("private_ip"),
            ssh_user=template.ssh_user,
            purpose=purpose,
            template_id=template.id,
            bootstrap_template_id=template.bootstrap_template,
            created_at=_now_iso(),
            last_started_at=_now_iso(),
            last_sync_at=_now_iso(),
        )

    def start(self, instance: InstanceRecord) -> InstanceRecord:
        _run_gcloud_no_json(
            "compute",
            "instances",
            "start",
            instance.name,
            "--zone",
            instance.zone,
            "--project",
            instance.project_or_account,
        )
        return self.describe(instance)

    def stop(self, instance: InstanceRecord) -> InstanceRecord:
        _run_gcloud_no_json(
            "compute",
            "instances",
            "stop",
            instance.name,
            "--zone",
            instance.zone,
            "--project",
            instance.project_or_account,
        )
        return self.describe(instance)

    def get_status(self, instance: InstanceRecord) -> InstanceRecord:
        return self.describe(instance)

    def describe(self, instance: InstanceRecord) -> InstanceRecord:
        data = _run_gcloud(
            "compute",
            "instances",
            "describe",
            instance.name,
            "--zone",
            instance.zone,
            "--project",
            instance.project_or_account,
        )
        if not data:
            instance.status = "UNKNOWN"
            instance.last_sync_at = _now_iso()
            return instance

        info = _parse_instance_info(data)
        instance.status = info.get("status", "UNKNOWN")
        instance.public_ip = info.get("public_ip")
        instance.private_ip = info.get("private_ip")
        instance.machine_type = info.get("machine_type", instance.machine_type)
        if "gpu_type" in info:
            instance.gpu_type = info["gpu_type"]
            instance.gpu_count = info.get("gpu_count", instance.gpu_count)
        instance.last_sync_at = _now_iso()

        if instance.status == "RUNNING" and not instance.last_started_at:
            instance.last_started_at = _now_iso()

        return instance

    def import_instance(self, **kwargs: str) -> InstanceRecord:
        instance_name = kwargs["instance_name"]
        zone = kwargs["zone"]
        project = kwargs["project"]
        ssh_alias = kwargs.get("ssh_alias")
        purpose = kwargs.get("purpose")
        template_id = kwargs.get("template_id")
        bootstrap_template = kwargs.get("bootstrap_template")

        data = _run_gcloud(
            "compute",
            "instances",
            "describe",
            instance_name,
            "--zone",
            zone,
            "--project",
            project,
        )
        if not data:
            raise GCPError(f"Instance {instance_name} not found in {zone}")

        info = _parse_instance_info(data)
        region = zone.rsplit("-", 1)[0]

        record = InstanceRecord(
            name=instance_name,
            provider="gcp",
            project_or_account=project,
            region=region,
            zone=info.get("zone", zone),
            machine_type=info.get("machine_type", ""),
            gpu_type=info.get("gpu_type"),
            gpu_count=info.get("gpu_count", 0),
            status=info.get("status", "UNKNOWN"),
            public_ip=info.get("public_ip"),
            private_ip=info.get("private_ip"),
            ssh_alias=ssh_alias,
            purpose=purpose,
            template_id=template_id,
            bootstrap_template_id=bootstrap_template,
            created_at=_now_iso(),
            last_sync_at=_now_iso(),
        )

        if record.status == "RUNNING":
            record.last_started_at = _now_iso()

        return record

    def render_ssh_target(self, instance: InstanceRecord) -> str:
        if instance.ssh_alias:
            return instance.ssh_alias
        user = instance.ssh_user or ""
        ip = instance.public_ip or instance.name
        if user:
            return f"{user}@{ip}"
        return ip

    def list_regions(self) -> list[str]:
        """List all available GCP compute regions."""
        data = _run_gcloud("compute", "regions", "list", check=False)
        if not data or not isinstance(data, list):
            return []
        return sorted(item["name"] for item in data if "name" in item)

    def list_quotas(self, region: str | None = None) -> list[QuotaResult]:
        if not region:
            return []

        results = []
        seen_metrics: set[str] = set()

        # 1. Legacy quotas from `gcloud compute regions describe`
        #    Covers: A100, T4, V100, P100, K80, L4 (legacy metric)
        data = _run_gcloud("compute", "regions", "describe", region)
        if data:
            for q in data.get("quotas", []):
                metric = q.get("metric", "")
                limit = q.get("limit", 0.0)
                usage = q.get("usage", 0.0)
                available = limit - usage
                status = "ok" if available > 0 else "blocked" if limit > 0 else "unknown"
                results.append(
                    QuotaResult(
                        provider="gcp",
                        region=region,
                        scope="region",
                        resource=metric,
                        limit=limit,
                        usage=usage,
                        available=available,
                        unit="count",
                        status=status,
                    )
                )
                seen_metrics.add(metric)

        # 2. Cloud Quotas API (serviceusage) for newer GPUs
        #    Covers: H100, H100 Mega, H200, B200, GB200, GB300 (committed)
        #    Single API call cached across all regions.
        cloud_quotas_by_region = self._get_cloud_quotas()
        for q in cloud_quotas_by_region.get(region, []):
            metric = q["metric"]
            if metric in seen_metrics:
                continue
            limit = q["limit"]
            usage = q["usage"]
            available = limit - usage
            status = "ok" if available > 0 else "blocked" if limit > 0 else "unknown"
            results.append(
                QuotaResult(
                    provider="gcp",
                    region=region,
                    scope="region",
                    resource=metric,
                    limit=limit,
                    usage=usage,
                    available=available,
                    unit="count",
                    status=status,
                )
            )

        return results

    def check_quota(self, template: VMTemplate, region: str | None = None) -> list[QuotaResult]:
        target_region = region or template.region or template.zone.rsplit("-", 1)[0]
        all_quotas = self.list_quotas(target_region)
        if not all_quotas:
            return [
                QuotaResult(
                    provider="gcp",
                    region=target_region,
                    scope="region",
                    resource="ALL",
                    limit=0,
                    usage=0,
                    available=0,
                    unit="count",
                    status="unknown",
                    reason="Could not retrieve quota data",
                    template_id=template.id,
                )
            ]

        relevant = []

        # Check GPU quota if template needs GPUs
        if template.gpu_type and template.gpu_count > 0:
            gpu_metric = "NVIDIA_L4_GPUS"  # default
            gpu_type_upper = template.gpu_type.upper()
            if "A100" in gpu_type_upper:
                gpu_metric = "NVIDIA_A100_GPUS"
            elif "T4" in gpu_type_upper:
                gpu_metric = "NVIDIA_T4_GPUS"
            elif "L4" in gpu_type_upper:
                gpu_metric = "NVIDIA_L4_GPUS"
            elif "V100" in gpu_type_upper:
                gpu_metric = "NVIDIA_V100_GPUS"

            gpu_quota = next((q for q in all_quotas if q.resource == gpu_metric), None)
            if gpu_quota:
                q = QuotaResult(
                    provider="gcp",
                    region=target_region,
                    scope="region",
                    resource=gpu_metric,
                    limit=gpu_quota.limit,
                    usage=gpu_quota.usage,
                    available=gpu_quota.available,
                    unit="GPUs",
                    status="ok" if gpu_quota.available >= template.gpu_count else "blocked",
                    reason=f"Need {template.gpu_count}, {gpu_quota.available:.0f} available"
                    if gpu_quota.available < template.gpu_count
                    else None,
                    template_id=template.id,
                )
                relevant.append(q)
            else:
                relevant.append(
                    QuotaResult(
                        provider="gcp",
                        region=target_region,
                        scope="region",
                        resource=gpu_metric,
                        limit=0,
                        usage=0,
                        available=0,
                        unit="GPUs",
                        status="unknown",
                        reason=f"Quota metric {gpu_metric} not found",
                        template_id=template.id,
                    )
                )

        # Check CPUS quota
        cpus_quota = next((q for q in all_quotas if q.resource == "CPUS"), None)
        if cpus_quota:
            relevant.append(
                QuotaResult(
                    provider="gcp",
                    region=target_region,
                    scope="region",
                    resource="CPUS",
                    limit=cpus_quota.limit,
                    usage=cpus_quota.usage,
                    available=cpus_quota.available,
                    unit="vCPUs",
                    status=cpus_quota.status,
                    template_id=template.id,
                )
            )

        return relevant if relevant else all_quotas
