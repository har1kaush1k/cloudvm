"""Bootstrap template loading and execution for cloudvm."""

from __future__ import annotations

import subprocess

from cloudvm.config import load_all_bootstrap_templates, load_bootstrap_template
from cloudvm.models import BootstrapTemplate, InstanceRecord
from cloudvm.output import console, print_error, print_success
from cloudvm.ssh import render_ssh_command


def show_bootstrap(name_or_id: str) -> BootstrapTemplate | None:
    """Look up a bootstrap template by ID. Also checks instance bootstrap_template_id."""
    template = load_bootstrap_template(name_or_id)
    if template:
        return template

    # Check if it's an instance name with a bootstrap template
    from cloudvm.registry import get_instance

    instance = get_instance(name_or_id)
    if instance and instance.bootstrap_template_id:
        return load_bootstrap_template(instance.bootstrap_template_id)
    return None


def print_bootstrap_detail(template: BootstrapTemplate) -> None:
    from rich.panel import Panel

    lines = [
        f"[bold]ID:[/bold]          {template.id}",
        f"[bold]Description:[/bold] {template.description}",
    ]
    if template.applies_to:
        lines.append(f"[bold]Applies to:[/bold]  {', '.join(template.applies_to)}")

    lines.append("")
    lines.append("[bold]Commands:[/bold]")
    for cmd in template.commands:
        lines.append(f"  $ {cmd}")

    if template.verification_commands:
        lines.append("")
        lines.append("[bold]Verification:[/bold]")
        for cmd in template.verification_commands:
            lines.append(f"  $ {cmd}")

    console.print(Panel("\n".join(lines), title=f"[bold]{template.id}[/bold]", expand=False))


def run_bootstrap(instance: InstanceRecord, template: BootstrapTemplate) -> bool:
    """Run bootstrap commands on a remote instance via SSH."""
    ssh_base = render_ssh_command(instance).split()  # ['ssh', 'target']

    console.print(f"[bold]Running bootstrap '{template.id}' on {instance.name}...[/bold]")

    for i, cmd in enumerate(template.commands, 1):
        console.print(f"  [{i}/{len(template.commands)}] {cmd}")
        result = subprocess.run([*ssh_base, cmd], capture_output=False)
        if result.returncode != 0:
            print_error(f"Command failed (exit {result.returncode}): {cmd}")
            return False

    if template.verification_commands:
        console.print("[bold]Running verification...[/bold]")
        for cmd in template.verification_commands:
            console.print(f"  $ {cmd}")
            result = subprocess.run([*ssh_base, cmd], capture_output=False)
            if result.returncode != 0:
                print_error(f"Verification failed: {cmd}")
                return False

    print_success(f"Bootstrap '{template.id}' completed on {instance.name}")
    return True


def list_bootstrap_templates() -> dict[str, BootstrapTemplate]:
    return load_all_bootstrap_templates()
