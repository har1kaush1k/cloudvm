"""Rich output formatting for cloudvm."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from cloudvm.models import InstanceRecord, QuotaResult, VMTemplate

if TYPE_CHECKING:
    from cloudvm.quota import GPUSearchResult

console = Console()
err_console = Console(stderr=True)


def _status_style(status: str) -> str:
    return {
        "RUNNING": "bold green",
        "STOPPED": "yellow",
        "TERMINATED": "yellow",
    }.get(status, "dim")


def _quota_status_style(status: str) -> str:
    return {
        "ok": "green",
        "blocked": "bold red",
    }.get(status, "yellow")


def _running_for(instance: InstanceRecord) -> str:
    if instance.status != "RUNNING" or not instance.last_started_at:
        return ""
    started = datetime.fromisoformat(instance.last_started_at)
    delta = datetime.now(UTC) - started
    hours = int(delta.total_seconds() // 3600)
    minutes = int((delta.total_seconds() % 3600) // 60)
    return f"{hours}h {minutes}m"


def print_status_table(instances: dict[str, InstanceRecord]) -> None:
    if not instances:
        console.print("[dim]No instances registered.[/dim]")
        return

    table = Table(title="VM Instances", show_lines=False)
    table.add_column("NAME", style="bold")
    table.add_column("PROVIDER")
    table.add_column("GPU")
    table.add_column("TYPE")
    table.add_column("STATUS")
    table.add_column("IP")
    table.add_column("SSH")
    table.add_column("PURPOSE", max_width=30)
    table.add_column("SYNCED", style="dim")

    for inst in instances.values():
        gpu = f"{inst.gpu_type} x{inst.gpu_count}" if inst.gpu_type else "-"
        ip = inst.public_ip or "-"
        ssh = inst.ssh_alias or inst.name
        purpose = inst.purpose or "-"
        synced = inst.last_sync_at[:16] if inst.last_sync_at else "-"
        status_text = Text(inst.status, style=_status_style(inst.status))

        table.add_row(
            inst.name,
            inst.provider,
            gpu,
            inst.machine_type,
            status_text,
            ip,
            ssh,
            purpose,
            synced,
        )

    console.print(table)


def print_status_detail(instance: InstanceRecord) -> None:
    lines = [
        f"[bold]Name:[/bold]       {instance.name}",
        f"[bold]Provider:[/bold]   {instance.provider}",
        f"[bold]Project:[/bold]    {instance.project_or_account}",
        f"[bold]Zone:[/bold]       {instance.zone}",
        f"[bold]Type:[/bold]       {instance.machine_type}",
    ]

    if instance.gpu_type:
        lines.append(f"[bold]GPU:[/bold]        {instance.gpu_type} x{instance.gpu_count}")

    status_text = f"[{_status_style(instance.status)}]{instance.status}[/{_status_style(instance.status)}]"
    lines.append(f"[bold]Status:[/bold]     {status_text}")

    if instance.public_ip:
        lines.append(f"[bold]Public IP:[/bold]  {instance.public_ip}")
    if instance.private_ip:
        lines.append(f"[bold]Private IP:[/bold] {instance.private_ip}")
    if instance.ssh_alias:
        lines.append(f"[bold]SSH Alias:[/bold]  {instance.ssh_alias}")
    if instance.purpose:
        lines.append(f"[bold]Purpose:[/bold]    {instance.purpose}")

    running_for = _running_for(instance)
    if running_for:
        lines.append(f"[bold]Running for:[/bold] {running_for}")
    lines.append(f"[bold]Total time:[/bold]  {instance.running_time_hours:.1f}h")

    if instance.last_sync_at:
        lines.append(f"[bold]Last sync:[/bold]  {instance.last_sync_at}")

    console.print(Panel("\n".join(lines), title=f"[bold]{instance.name}[/bold]", expand=False))


def print_quota_table(results: list[QuotaResult]) -> None:
    if not results:
        console.print("[dim]No quota data available.[/dim]")
        return

    table = Table(title="Quota", show_lines=False)
    table.add_column("PROVIDER")
    table.add_column("REGION")
    table.add_column("RESOURCE")
    table.add_column("LIMIT", justify="right")
    table.add_column("USAGE", justify="right")
    table.add_column("AVAILABLE", justify="right")
    table.add_column("UNIT")
    table.add_column("STATUS")

    for q in results:
        status_text = Text(q.status.upper(), style=_quota_status_style(q.status))
        table.add_row(
            q.provider,
            q.region,
            q.resource,
            f"{q.limit:.0f}",
            f"{q.usage:.0f}",
            f"{q.available:.0f}",
            q.unit,
            status_text,
        )

    console.print(table)


def print_quota_check(results: list[QuotaResult], template_id: str | None = None) -> None:
    blocked = [r for r in results if r.status == "blocked"]
    ok = [r for r in results if r.status == "ok"]
    unknown = [r for r in results if r.status == "unknown"]

    title = f"Quota Check: {template_id}" if template_id else "Quota Check"

    lines = []
    if blocked:
        lines.append("[bold red]BLOCKED[/bold red] — insufficient quota:")
        for r in blocked:
            reason = f" ({r.reason})" if r.reason else ""
            lines.append(f"  {r.resource}: need more than {r.available:.0f} {r.unit} available{reason}")
    if ok:
        lines.append(f"[green]OK[/green] — {len(ok)} resource(s) have sufficient quota")
    if unknown:
        lines.append(f"[yellow]UNKNOWN[/yellow] — {len(unknown)} resource(s) could not be checked")

    console.print(Panel("\n".join(lines), title=title, expand=False))


def print_template_detail(template: VMTemplate) -> None:
    lines = [
        f"[bold]ID:[/bold]         {template.id}",
        f"[bold]Provider:[/bold]   {template.provider}",
        f"[bold]Project:[/bold]    {template.project_or_account}",
        f"[bold]Region:[/bold]     {template.region}",
        f"[bold]Zone:[/bold]       {template.zone}",
        f"[bold]Type:[/bold]       {template.machine_type}",
    ]
    if template.gpu_type:
        lines.append(f"[bold]GPU:[/bold]        {template.gpu_type} x{template.gpu_count}")
    lines.append(f"[bold]Disk:[/bold]       {template.disk_gb}GB ({template.disk_type})")
    if template.image_family:
        lines.append(f"[bold]Image:[/bold]      {template.image_family}")
    if template.ssh_user:
        lines.append(f"[bold]SSH User:[/bold]   {template.ssh_user}")
    if template.bootstrap_template:
        lines.append(f"[bold]Bootstrap:[/bold]  {template.bootstrap_template}")
    if template.labels:
        labels_str = ", ".join(f"{k}={v}" for k, v in template.labels.items())
        lines.append(f"[bold]Labels:[/bold]     {labels_str}")

    console.print(Panel("\n".join(lines), title=f"[bold]{template.id}[/bold]", expand=False))


def print_template_list(templates: dict[str, VMTemplate]) -> None:
    if not templates:
        console.print("[dim]No templates found.[/dim]")
        return

    table = Table(title="VM Templates", show_lines=False)
    table.add_column("ID", style="bold")
    table.add_column("PROVIDER")
    table.add_column("ZONE")
    table.add_column("TYPE")
    table.add_column("GPU")
    table.add_column("DISK")

    for t in templates.values():
        gpu = f"{t.gpu_type} x{t.gpu_count}" if t.gpu_type else "-"
        table.add_row(t.id, t.provider, t.zone, t.machine_type, gpu, f"{t.disk_gb}GB")

    console.print(table)


def print_gpu_search(result: GPUSearchResult) -> None:
    from cloudvm.quota import quota_request_url

    title = f"GPU Search: {result.gpu_name.upper()}"

    if result.available:
        table = Table(title="Available now", show_lines=False, title_style="bold green")
        table.add_column("PROVIDER", style="bold")
        table.add_column("REGION")
        table.add_column("METRIC")
        table.add_column("AVAILABLE", justify="right", style="green")
        table.add_column("LIMIT", justify="right")
        for q in result.available:
            table.add_row(q.provider, q.region, q.resource, f"{q.available:.0f}", f"{q.limit:.0f}")
        console.print()
        console.print(table)

    if result.at_capacity:
        table = Table(
            title="Insufficient quota (need increase)",
            show_lines=False, title_style="bold yellow",
        )
        table.add_column("PROVIDER", style="bold")
        table.add_column("REGION")
        table.add_column("METRIC")
        table.add_column("AVAILABLE", justify="right")
        table.add_column("LIMIT", justify="right")
        table.add_column("NOTE")
        for q in result.at_capacity:
            table.add_row(
                q.provider, q.region, q.resource, f"{q.available:.0f}", f"{q.limit:.0f}", q.reason or "",
            )
        console.print()
        console.print(table)

        # Show request links for quota increases
        key_regions: dict[tuple[str, str], list[str]] = {}
        for q in result.at_capacity:
            key_regions.setdefault((q.provider, q.resource), []).append(q.region)
        console.print("[bold yellow]Request quota increase:[/bold yellow]")
        for (prov, metric), regions in sorted(key_regions.items()):
            sorted_regions = sorted(set(regions))
            for r in sorted_regions:
                url = quota_request_url(prov, metric, r)
                if url:
                    console.print(f"  {r}: [dim]{url}[/dim]")

    if result.request_quota:
        # Group by (provider, metric) → regions, so each link is specific
        key_regions: dict[tuple[str, str], list[str]] = {}
        for q in result.request_quota:
            key_regions.setdefault((q.provider, q.resource), []).append(q.region)

        console.print()
        console.print("[bold red]No quota allocated — request needed:[/bold red]")
        for (prov, metric), regions in sorted(key_regions.items()):
            sorted_regions = sorted(set(regions))
            console.print(f"\n  [bold]{prov}[/bold] / [cyan]{metric}[/cyan]")
            console.print(f"  Regions: {', '.join(sorted_regions)}")
            # Show per-region deep links
            for r in sorted_regions:
                url = quota_request_url(prov, metric, r)
                if url:
                    console.print(f"    {r}: [dim]{url}[/dim]")

    if not result.available and not result.at_capacity and not result.request_quota:
        console.print(
            f"\n[dim]No GPU quota metrics matching '{result.gpu_name}' found in any queried region.[/dim]",
        )

    # Summary panel
    console.print()
    lines = []
    if result.available:
        lines.append(f"[bold green]{len(result.available)}[/bold green] region(s) with GPUs available")
    if result.at_capacity:
        lines.append(f"[bold yellow]{len(result.at_capacity)}[/bold yellow] region(s) with insufficient quota")
    if result.request_quota:
        n_providers = len({q.provider for q in result.request_quota})
        n_regions = len(result.request_quota)
        lines.append(
            f"[bold red]{n_regions}[/bold red] region(s) across {n_providers} provider(s) need quota request",
        )
    if result.not_found:
        lines.append(f"[dim]{len(result.not_found)} region(s) — GPU not offered[/dim]")
    console.print(Panel("\n".join(lines), title=title, expand=False))


def print_error(message: str) -> None:
    err_console.print(f"[bold red]Error:[/bold red] {message}")


def print_success(message: str) -> None:
    console.print(f"[bold green]OK:[/bold green] {message}")


def print_warning(message: str) -> None:
    console.print(f"[bold yellow]Warning:[/bold yellow] {message}")
