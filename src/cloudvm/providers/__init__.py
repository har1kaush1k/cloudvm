"""Cloud provider implementations."""

from __future__ import annotations

from cloudvm.providers.aws import AWSProvider
from cloudvm.providers.azure import AzureProvider
from cloudvm.providers.base import Provider
from cloudvm.providers.gcp import GCPProvider

_PROVIDERS: dict[str, type[Provider]] = {
    "gcp": GCPProvider,
    "aws": AWSProvider,
    "azure": AzureProvider,
}


def get_provider(name: str) -> Provider:
    cls = _PROVIDERS.get(name)
    if cls is None:
        raise ValueError(f"Unknown provider: {name}")
    return cls()
