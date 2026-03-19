"""Tests for import flow and provider scaffolds."""


import pytest

from cloudvm.providers.aws import AWSProvider
from cloudvm.providers.azure import AzureProvider


class TestAWSScaffold:
    def test_provision_exits_3(self, sample_template):
        provider = AWSProvider()
        sample_template.provider = "aws"
        with pytest.raises(SystemExit) as exc_info:
            provider.provision(sample_template, "test", None)
        assert exc_info.value.code == 3

    def test_start_exits_3(self, sample_instance):
        provider = AWSProvider()
        with pytest.raises(SystemExit) as exc_info:
            provider.start(sample_instance)
        assert exc_info.value.code == 3

    def test_render_ssh_target(self, sample_instance):
        provider = AWSProvider()
        sample_instance.ssh_user = "ec2-user"
        assert provider.render_ssh_target(sample_instance) == "ec2-user@1.2.3.4"

    def test_list_quotas_no_region(self):
        provider = AWSProvider()
        assert provider.list_quotas() == []


class TestAzureScaffold:
    def test_provision_exits_3(self, sample_template):
        provider = AzureProvider()
        sample_template.provider = "azure"
        with pytest.raises(SystemExit) as exc_info:
            provider.provision(sample_template, "test", None)
        assert exc_info.value.code == 3

    def test_render_ssh_target(self, sample_instance):
        provider = AzureProvider()
        sample_instance.ssh_user = "azureuser"
        assert provider.render_ssh_target(sample_instance) == "azureuser@1.2.3.4"

    def test_list_quotas_no_region(self):
        provider = AzureProvider()
        assert provider.list_quotas() == []
