"""SSH connection, command rendering, and config generation for cloudvm."""

from __future__ import annotations

import os

from cloudvm.models import InstanceRecord


def _default_ssh_user(instance: InstanceRecord) -> str:
    """Infer SSH user: explicit > provider default > local username."""
    if instance.ssh_user:
        return instance.ssh_user
    if instance.provider == "aws":
        return "ec2-user"
    if instance.provider == "azure":
        return "azureuser"
    # GCP default is the local OS username
    return os.environ.get("USER", "")


def render_ssh_args(instance: InstanceRecord) -> list[str]:
    """Return the argv list for an SSH connection.

    For GCP: uses `gcloud compute ssh` which handles keygen, key pushing
    to instance/project metadata, and connection automatically.
    For others: uses raw `ssh`.
    """
    if instance.provider == "gcp":
        args = [
            "gcloud",
            "compute",
            "ssh",
            instance.name,
            "--zone",
            instance.zone,
            "--project",
            instance.project_or_account,
        ]
        return args

    # Non-GCP: raw ssh
    if instance.ssh_alias:
        return ["ssh", instance.ssh_alias]
    user = _default_ssh_user(instance)
    ip = instance.public_ip or instance.name
    target = f"{user}@{ip}" if user else ip
    return ["ssh", target]


def render_ssh_command(instance: InstanceRecord) -> str:
    return " ".join(render_ssh_args(instance))


def render_ssh_config_block(instance: InstanceRecord) -> str:
    host = instance.ssh_alias or instance.name
    ip = instance.public_ip or "UNKNOWN"
    user = _default_ssh_user(instance) or "your_user"

    lines = [
        f"Host {host}",
        f"    HostName {ip}",
        f"    User {user}",
        "    IdentityFile ~/.ssh/google_compute_engine" if instance.provider == "gcp" else "",
        "    StrictHostKeyChecking no",
        "    UserKnownHostsFile /dev/null",
    ]
    return "\n".join(line for line in lines if line)


def exec_ssh(instance: InstanceRecord) -> None:
    """Replace the current process with an SSH connection to the instance.

    For GCP this delegates to `gcloud compute ssh` which handles:
    - SSH key generation (~/.ssh/google_compute_engine) if needed
    - Pushing the public key to instance/project metadata
    - Connecting with the correct user
    - OS Login support if enabled
    """
    args = render_ssh_args(instance)
    os.execvp(args[0], args)
