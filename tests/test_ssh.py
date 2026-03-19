"""Tests for SSH rendering."""

from cloudvm.models import InstanceRecord
from cloudvm.ssh import render_ssh_args, render_ssh_command, render_ssh_config_block


def test_gcp_uses_gcloud_ssh(sample_instance):
    """GCP instances should use gcloud compute ssh."""
    args = render_ssh_args(sample_instance)
    assert args[0] == "gcloud"
    assert "compute" in args
    assert "ssh" in args
    assert "test-vm" in args
    assert "--zone" in args
    assert "--project" in args


def test_gcp_command_string(sample_instance):
    cmd = render_ssh_command(sample_instance)
    assert cmd.startswith("gcloud compute ssh")
    assert "test-vm" in cmd


def test_ssh_command_with_alias_non_gcp():
    inst = InstanceRecord(
        name="x", provider="aws", project_or_account="p", region="r", zone="z",
        machine_type="m", public_ip="5.6.7.8", ssh_alias="myvm",
    )
    assert render_ssh_command(inst) == "ssh myvm"


def test_ssh_command_with_user_non_gcp():
    inst = InstanceRecord(
        name="x", provider="aws", project_or_account="p", region="r", zone="z",
        machine_type="m", public_ip="5.6.7.8", ssh_user="ec2-user",
    )
    assert render_ssh_command(inst) == "ssh ec2-user@5.6.7.8"


def test_ssh_config_block(sample_instance):
    sample_instance.ssh_alias = "myvm"
    block = render_ssh_config_block(sample_instance)
    assert "Host myvm" in block
    assert "HostName 1.2.3.4" in block
    assert "User testuser" in block
    assert "google_compute_engine" in block  # GCP identity file


def test_ssh_config_block_non_gcp():
    inst = InstanceRecord(
        name="x", provider="aws", project_or_account="p", region="r", zone="z",
        machine_type="m", public_ip="5.6.7.8", ssh_user="ec2-user",
    )
    block = render_ssh_config_block(inst)
    assert "Host x" in block
    assert "google_compute_engine" not in block
