"""Tests for CLI commands."""

import json
from unittest.mock import patch

from typer.testing import CliRunner

from cloudvm.cli import app
from tests.conftest import GCP_DESCRIBE_RESPONSE

runner = CliRunner()


class TestStatusCommand:
    def test_status_no_args_empty(self, tmp_state_dir):
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0
        assert "No instances" in result.output

    def test_status_no_args_with_instances(self, populated_registry, monkeypatch):
        monkeypatch.setenv("COLUMNS", "200")
        result = runner.invoke(app, ["status"])
        assert result.exit_code == 0
        assert "test" in result.output

    def test_status_named_not_found(self, tmp_state_dir):
        result = runner.invoke(app, ["status", "nonexistent"])
        assert result.exit_code == 2

    def test_status_named_live_query(self, populated_registry):
        import subprocess

        mock_result = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=json.dumps(GCP_DESCRIBE_RESPONSE), stderr=""
        )
        with patch("cloudvm.providers.gcp.subprocess.run", return_value=mock_result):
            result = runner.invoke(app, ["status", "test-vm"])
        assert result.exit_code == 0
        assert "test-vm" in result.output


class TestSSHCommand:
    def test_ssh_not_found(self, tmp_state_dir):
        result = runner.invoke(app, ["ssh", "nonexistent"])
        assert result.exit_code == 2

    def test_ssh_show_prints_command(self, populated_registry):
        result = runner.invoke(app, ["ssh", "--show", "test-vm"])
        assert result.exit_code == 0
        assert "gcloud compute ssh" in result.output

    def test_ssh_connect_execs(self, populated_registry):
        with patch("cloudvm.ssh.os.execvp") as mock_exec:
            result = runner.invoke(app, ["ssh", "test-vm"])
        assert result.exit_code == 0
        mock_exec.assert_called_once()
        args = mock_exec.call_args
        assert args[0][0] == "gcloud"


class TestConfigCommands:
    def test_config_list(self):
        result = runner.invoke(app, ["config", "list"])
        assert result.exit_code == 0
        assert "gcp-l4-dev" in result.output

    def test_config_show(self):
        result = runner.invoke(app, ["config", "show", "gcp-l4-dev"])
        assert result.exit_code == 0
        assert "nvidia-l4" in result.output

    def test_config_show_not_found(self):
        result = runner.invoke(app, ["config", "show", "nonexistent"])
        assert result.exit_code == 2


class TestVersionFlag:
    def test_version(self):
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0
        assert "0.1.0" in result.output


class TestNotesCommand:
    def test_notes_not_found(self, tmp_state_dir):
        result = runner.invoke(app, ["notes", "nonexistent"])
        assert result.exit_code == 2

    def test_notes_creates_file(self, populated_registry):
        result = runner.invoke(app, ["notes", "test-vm"])
        assert result.exit_code == 0
        assert "test-vm" in result.output


class TestStartStopCommands:
    def test_start_not_found(self, tmp_state_dir):
        result = runner.invoke(app, ["start", "nonexistent"])
        assert result.exit_code == 2

    def test_stop_not_found(self, tmp_state_dir):
        result = runner.invoke(app, ["stop", "nonexistent"])
        assert result.exit_code == 2

    def test_start_success(self, populated_registry):
        import subprocess

        mock_results = [
            subprocess.CompletedProcess(args=[], returncode=0, stdout="Starting...", stderr=""),
            subprocess.CompletedProcess(
                args=[], returncode=0, stdout=json.dumps(GCP_DESCRIBE_RESPONSE), stderr=""
            ),
        ]
        with patch("cloudvm.providers.gcp.subprocess.run", side_effect=mock_results):
            result = runner.invoke(app, ["start", "test-vm"])
        assert result.exit_code == 0

    def test_stop_success(self, populated_registry):
        import subprocess

        stopped = {**GCP_DESCRIBE_RESPONSE, "status": "STOPPED"}
        mock_results = [
            subprocess.CompletedProcess(args=[], returncode=0, stdout="Stopping...", stderr=""),
            subprocess.CompletedProcess(
                args=[], returncode=0, stdout=json.dumps(stopped), stderr=""
            ),
        ]
        with patch("cloudvm.providers.gcp.subprocess.run", side_effect=mock_results):
            result = runner.invoke(app, ["stop", "test-vm"])
        assert result.exit_code == 0


class TestImportCommand:
    def test_import_gcp(self, tmp_state_dir):
        import subprocess

        mock_result = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=json.dumps(GCP_DESCRIBE_RESPONSE), stderr=""
        )
        with patch("cloudvm.providers.gcp.subprocess.run", return_value=mock_result):
            result = runner.invoke(app, [
                "import", "gcp", "test-vm",
                "--zone", "us-west1-a",
                "--project", "test-project",
                "--purpose", "testing",
            ])
        assert result.exit_code == 0
        assert "Imported" in result.output


class TestQuotaCommands:
    def test_quota_list_no_provider(self):
        result = runner.invoke(app, ["quota", "list"])
        assert result.exit_code == 2

    def test_quota_check_not_found(self):
        result = runner.invoke(app, ["quota", "check", "--config", "nonexistent"])
        assert result.exit_code == 2
