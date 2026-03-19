"""CLI entry point for cloudvm."""

from __future__ import annotations

import os
import subprocess
from typing import Annotated

import typer

from cloudvm import __version__
from cloudvm.config import (
    ensure_state_dirs,
    load_all_templates,
    load_bootstrap_template,
    load_template,
    notes_dir,
)
from cloudvm.models import _now_iso
from cloudvm.output import (
    console,
    print_error,
    print_gpu_search,
    print_quota_check,
    print_quota_table,
    print_status_detail,
    print_status_table,
    print_success,
    print_template_detail,
    print_template_list,
    print_warning,
)
from cloudvm.providers import get_provider
from cloudvm.quota import any_blocked, available_groups, resolve_regions, search_gpu_quota
from cloudvm.quota import check_quota as do_check_quota
from cloudvm.quota import list_quotas as do_list_quotas
from cloudvm.registry import (
    accumulate_running_time,
    get_instance,
    load_registry,
    log_event,
    upsert_instance,
)
from cloudvm.ssh import exec_ssh, render_ssh_command, render_ssh_config_block

app = typer.Typer(name="vm", help="Manage cloud GPU VMs across providers.", no_args_is_help=True)
quota_app = typer.Typer(name="quota", help="Query and check cloud GPU quotas.")
bootstrap_app = typer.Typer(name="bootstrap", help="Manage bootstrap templates.")
config_app = typer.Typer(name="config", help="Manage VM templates.")
import_app = typer.Typer(name="import", help="Import existing cloud instances.")

app.add_typer(quota_app, name="quota")
app.add_typer(bootstrap_app, name="bootstrap")
app.add_typer(config_app, name="config")
app.add_typer(import_app, name="import")


def version_callback(value: bool) -> None:
    if value:
        console.print(f"vm {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool | None, typer.Option("--version", "-v", help="Show version.", callback=version_callback, is_eager=True)
    ] = None,
) -> None:
    pass


# --- provision ---


@app.command()
def provision(
    config: Annotated[str, typer.Option("--config", "-c", help="Template ID to use.")],
    name: Annotated[str, typer.Option("--name", "-n", help="Instance name.")],
    purpose: Annotated[str | None, typer.Option("--purpose", "-p", help="Purpose of this VM.")] = None,
    force: Annotated[bool, typer.Option("--force", "-f", help="Skip quota check.")] = False,
) -> None:
    """Provision a new VM from a template."""
    template = load_template(config)
    if not template:
        print_error(f"Template '{config}' not found.")
        raise typer.Exit(2)

    if not force:
        results = do_check_quota(template)
        if any_blocked(results):
            print_quota_check(results, template.id)
            print_error("Quota check failed. Use --force to skip.")
            raise typer.Exit(4)

    provider = get_provider(template.provider)
    try:
        instance = provider.provision(template, name, purpose)
    except Exception as e:
        print_error(str(e))
        raise typer.Exit(1)

    upsert_instance(instance)
    log_event(name, "provisioned", status_after=instance.status)
    print_success(f"Provisioned {name}")
    print_status_detail(instance)


# --- start ---


@app.command()
def start(
    name: Annotated[str, typer.Argument(help="Instance name.")],
) -> None:
    """Start a stopped VM."""
    instance = get_instance(name)
    if not instance:
        print_error(f"Instance '{name}' not found in registry.")
        raise typer.Exit(2)

    provider = get_provider(instance.provider)
    status_before = instance.status
    try:
        instance = provider.start(instance)
    except Exception as e:
        print_error(str(e))
        raise typer.Exit(1)

    instance.last_started_at = _now_iso()
    upsert_instance(instance)
    log_event(name, "started", status_before=status_before, status_after=instance.status)
    print_success(f"Started {name}")
    print_status_detail(instance)


# --- stop ---


@app.command()
def stop(
    name: Annotated[str, typer.Argument(help="Instance name.")],
) -> None:
    """Stop a running VM."""
    instance = get_instance(name)
    if not instance:
        print_error(f"Instance '{name}' not found in registry.")
        raise typer.Exit(2)

    status_before = instance.status
    accumulate_running_time(instance)

    provider = get_provider(instance.provider)
    try:
        instance = provider.stop(instance)
    except Exception as e:
        print_error(str(e))
        raise typer.Exit(1)

    instance.last_stopped_at = _now_iso()
    upsert_instance(instance)
    log_event(name, "stopped", status_before=status_before, status_after=instance.status)
    print_success(f"Stopped {name} (accumulated {instance.running_time_hours:.1f}h total)")
    print_status_detail(instance)


# --- status ---


@app.command()
def status(
    name: Annotated[str | None, typer.Argument(help="Instance name (omit for cached list).")] = None,
) -> None:
    """Show VM status. Without a name, shows cached registry table."""
    if name is None:
        instances = load_registry()
        print_status_table(instances)
        return

    instance = get_instance(name)
    if not instance:
        print_error(f"Instance '{name}' not found in registry.")
        raise typer.Exit(2)

    provider = get_provider(instance.provider)
    try:
        instance = provider.get_status(instance)
    except Exception as e:
        print_warning(f"Live query failed: {e}")

    upsert_instance(instance)
    log_event(name, "synced", status_after=instance.status)
    print_status_detail(instance)


# --- ssh ---


@app.command()
def ssh(
    name: Annotated[str, typer.Argument(help="Instance name.")],
    show: Annotated[
        bool, typer.Option("--show", "-s", help="Print SSH command and config instead of connecting.")
    ] = False,
) -> None:
    """SSH into a VM. Use --show to print the command instead."""
    instance = get_instance(name)
    if not instance:
        print_error(f"Instance '{name}' not found in registry.")
        raise typer.Exit(2)

    if show:
        cmd = render_ssh_command(instance)
        config_block = render_ssh_config_block(instance)
        console.print(f"[bold]SSH command:[/bold]\n  {cmd}\n")
        console.print("[bold]~/.ssh/config snippet:[/bold]")
        console.print(config_block)
        return

    # Actually connect — exec replaces this process
    exec_ssh(instance)


# --- notes ---


@app.command()
def notes(
    name: Annotated[str, typer.Argument(help="Instance name.")],
) -> None:
    """Open or create notes for a VM."""
    instance = get_instance(name)
    if not instance:
        print_error(f"Instance '{name}' not found in registry.")
        raise typer.Exit(2)

    ensure_state_dirs()
    notes_path = notes_dir() / f"{name}.md"

    if not notes_path.exists():
        notes_path.write_text(f"# {name}\n\n")
        instance.notes_path = f"notes/{name}.md"
        upsert_instance(instance)

    console.print(f"[bold]Notes:[/bold] {notes_path}")

    editor = os.environ.get("EDITOR")
    if editor:
        subprocess.run([editor, str(notes_path)])


# --- import gcp ---


@import_app.command("gcp")
def import_gcp(
    instance_name: Annotated[str, typer.Argument(help="GCP instance name.")],
    zone: Annotated[str, typer.Option("--zone", "-z", help="GCP zone.")],
    project: Annotated[str, typer.Option("--project", "-p", help="GCP project ID.")],
    ssh_alias: Annotated[str | None, typer.Option("--ssh-alias", help="SSH config alias.")] = None,
    purpose: Annotated[str | None, typer.Option("--purpose", help="Purpose of this VM.")] = None,
    template_id: Annotated[str | None, typer.Option("--template-id", help="Associated template ID.")] = None,
    bootstrap_template: Annotated[
        str | None, typer.Option("--bootstrap-template", help="Bootstrap template ID.")
    ] = None,
) -> None:
    """Import an existing GCP instance into the registry."""
    provider = get_provider("gcp")
    try:
        instance = provider.import_instance(
            instance_name=instance_name,
            zone=zone,
            project=project,
            ssh_alias=ssh_alias or "",
            purpose=purpose or "",
            template_id=template_id or "",
            bootstrap_template=bootstrap_template or "",
        )
    except Exception as e:
        print_error(str(e))
        raise typer.Exit(1)

    # Clean up empty strings from optional fields
    if not instance.ssh_alias:
        instance.ssh_alias = None
    if not instance.purpose:
        instance.purpose = None
    if not instance.template_id:
        instance.template_id = None
    if not instance.bootstrap_template_id:
        instance.bootstrap_template_id = None

    upsert_instance(instance)
    log_event(instance_name, "imported", status_after=instance.status)
    print_success(f"Imported {instance_name}")
    print_status_detail(instance)


# --- quota list ---


@quota_app.command("list")
def quota_list(
    provider: Annotated[str | None, typer.Argument(help="Provider (gcp, aws, azure).")] = None,
    region: Annotated[
        str | None,
        typer.Option("--region", "-r", help="Region or group (na, eu, apac, sa, me)."),
    ] = None,
) -> None:
    """List quotas for a provider and region.

    --region accepts a specific region (us-west1) or a group alias
    (na, eu, apac, sa, me) to query all regions in that area.
    If omitted, queries regions from registered instances.
    """
    if not provider:
        print_error("Provider is required (gcp, aws, azure).")
        raise typer.Exit(2)

    # Resolve region input to concrete region list
    regions: list[str] = []
    if region:
        regions = resolve_regions(provider, region)
        if not regions:
            groups = ", ".join(available_groups())
            print_error(f"No regions found for '{region}'. Groups: {groups}")
            raise typer.Exit(2)
        if len(regions) > 1:
            console.print(f"[dim]Querying {len(regions)} regions: {', '.join(regions)}[/dim]")
    else:
        instances = load_registry()
        regions = sorted({inst.region for inst in instances.values() if inst.provider == provider})
        if not regions:
            groups = ", ".join(available_groups())
            print_error(
                f"No --region specified and no {provider} instances in registry. "
                f"Use --region <region> or a group: {groups}"
            )
            raise typer.Exit(2)

    all_results = []
    for r in regions:
        try:
            all_results.extend(do_list_quotas(provider, r))
        except ValueError as e:
            print_error(str(e))
            raise typer.Exit(2)
        except Exception as e:
            print_error(str(e))
            raise typer.Exit(1)

    print_quota_table(all_results)


# --- quota check ---


@quota_app.command("check")
def quota_check(
    config: Annotated[str, typer.Option("--config", "-c", help="Template ID to check.")],
    region: Annotated[str | None, typer.Option("--region", "-r", help="Override region.")] = None,
) -> None:
    """Check if quota is sufficient for a template."""
    template = load_template(config)
    if not template:
        print_error(f"Template '{config}' not found.")
        raise typer.Exit(2)

    try:
        results = do_check_quota(template, region)
    except Exception as e:
        print_error(str(e))
        raise typer.Exit(1)

    print_quota_check(results, template.id)
    if any_blocked(results):
        raise typer.Exit(4)


# --- quota search ---


@quota_app.command("search")
def quota_search(
    gpu: Annotated[str, typer.Argument(help="GPU type to search for (e.g. a100, l4, t4, h100).")],
    provider: Annotated[
        str | None,
        typer.Option("--provider", "-p", help="Provider to search (omit for all)."),
    ] = None,
    region: Annotated[
        str | None,
        typer.Option("--region", "-r", help="Region or group (na, eu, apac, sa, me)."),
    ] = None,
    count: Annotated[int, typer.Option("--count", "-n", help="Number of GPUs needed.")] = 1,
) -> None:
    """Search for GPU availability across all providers and regions.

    Scans regions for a specific GPU type and shows where GPUs are available,
    where quota exists but is used, and where you need to request quota
    (with links to the provider console).
    """
    from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn

    providers_list = [provider] if provider else None

    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("{task.completed}/{task.total} regions"),
            console=console,
            transient=True,
        ) as progress:
            task = progress.add_task(f"Searching for {gpu.upper()} x{count}...", total=None)

            def on_progress(completed: int, total: int) -> None:
                progress.update(task, completed=completed, total=total)

            result = search_gpu_quota(gpu, providers_list, region, count, on_progress=on_progress)
    except Exception as e:
        print_error(str(e))
        raise typer.Exit(1)

    print_gpu_search(result)


# --- bootstrap show ---


@bootstrap_app.command("show")
def bootstrap_show(
    name: Annotated[str, typer.Argument(help="Bootstrap template ID or instance name.")],
) -> None:
    """Show a bootstrap template."""
    from cloudvm.bootstrap import print_bootstrap_detail, show_bootstrap

    template = show_bootstrap(name)
    if not template:
        print_error(f"Bootstrap template '{name}' not found.")
        raise typer.Exit(2)

    print_bootstrap_detail(template)


# --- bootstrap run ---


@bootstrap_app.command("run")
def bootstrap_run(
    name: Annotated[str, typer.Argument(help="Instance name or bootstrap template ID.")],
) -> None:
    """Run bootstrap commands on a VM."""
    from cloudvm.bootstrap import run_bootstrap

    instance = get_instance(name)
    if instance and instance.bootstrap_template_id:
        template = load_bootstrap_template(instance.bootstrap_template_id)
        if not template:
            print_error(f"Bootstrap template '{instance.bootstrap_template_id}' not found.")
            raise typer.Exit(2)
        success = run_bootstrap(instance, template)
        if not success:
            raise typer.Exit(1)
        return

    # Maybe name is a template ID — need an instance name too
    template = load_bootstrap_template(name)
    if template:
        print_error("When using a template ID directly, run against a specific instance: vm bootstrap run <instance>")
        raise typer.Exit(2)

    if not instance:
        print_error(f"Instance '{name}' not found and '{name}' is not a bootstrap template.")
        raise typer.Exit(2)

    print_error(f"Instance '{name}' has no bootstrap template configured.")
    raise typer.Exit(2)


# --- config list ---


@config_app.command("list")
def config_list() -> None:
    """List all available VM templates."""
    templates = load_all_templates()
    print_template_list(templates)


# --- config show ---


@config_app.command("show")
def config_show(
    template: Annotated[str, typer.Argument(help="Template ID.")],
) -> None:
    """Show details of a VM template."""
    t = load_template(template)
    if not t:
        print_error(f"Template '{template}' not found.")
        raise typer.Exit(2)

    print_template_detail(t)
