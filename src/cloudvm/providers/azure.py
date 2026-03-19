"""Azure provider — quota support only, lifecycle methods raise exit code 3."""

from __future__ import annotations

import json
import subprocess
import sys

from cloudvm.models import InstanceRecord, QuotaResult, VMTemplate


class AzureProvider:
    def validate_template(self, template: VMTemplate) -> None:
        if template.provider != "azure":
            raise ValueError(f"Template provider is '{template.provider}', expected 'azure'")

    def _not_implemented(self, action: str) -> None:
        from cloudvm.output import print_error

        print_error(f"Azure {action} is not implemented in v1. Use the Azure portal.")
        sys.exit(3)

    def provision(self, template: VMTemplate, name: str, purpose: str | None) -> InstanceRecord:
        self._not_implemented("provision")
        raise SystemExit(3)

    def start(self, instance: InstanceRecord) -> InstanceRecord:
        self._not_implemented("start")
        raise SystemExit(3)

    def stop(self, instance: InstanceRecord) -> InstanceRecord:
        self._not_implemented("stop")
        raise SystemExit(3)

    def get_status(self, instance: InstanceRecord) -> InstanceRecord:
        self._not_implemented("get_status")
        raise SystemExit(3)

    def describe(self, instance: InstanceRecord) -> InstanceRecord:
        self._not_implemented("describe")
        raise SystemExit(3)

    def import_instance(self, **kwargs: str) -> InstanceRecord:
        self._not_implemented("import")
        raise SystemExit(3)

    def render_ssh_target(self, instance: InstanceRecord) -> str:
        user = instance.ssh_user or "azureuser"
        ip = instance.public_ip or instance.name
        return f"{user}@{ip}"

    def list_quotas(self, region: str | None = None) -> list[QuotaResult]:
        if not region:
            return []

        try:
            cmd = [
                "az",
                "vm",
                "list-usage",
                "--location",
                region,
                "--output",
                "json",
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            if result.returncode != 0:
                return []

            data = json.loads(result.stdout)
            results = []
            for item in data:
                name = item.get("name", {}).get("value", "")
                limit = item.get("limit", 0)
                current = item.get("currentValue", 0)
                results.append(
                    QuotaResult(
                        provider="azure",
                        region=region,
                        scope="region",
                        resource=name,
                        limit=float(limit),
                        usage=float(current),
                        available=float(limit - current),
                        unit="count",
                        status="ok" if limit > current else "blocked" if limit > 0 else "unknown",
                    )
                )
            return results
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def check_quota(self, template: VMTemplate, region: str | None = None) -> list[QuotaResult]:
        target_region = region or template.region
        quotas = self.list_quotas(target_region)
        if not quotas:
            return [
                QuotaResult(
                    provider="azure",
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
        return quotas
