"""Data models for cloudvm."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class InstanceRecord:
    name: str
    provider: str  # gcp | aws | azure
    project_or_account: str
    region: str
    zone: str
    machine_type: str
    gpu_type: str | None = None
    gpu_count: int = 0
    provider_id: str | None = None
    status: str = "UNKNOWN"  # RUNNING | STOPPED | TERMINATED | UNKNOWN
    public_ip: str | None = None
    private_ip: str | None = None
    ssh_user: str | None = None
    ssh_alias: str | None = None
    purpose: str | None = None
    template_id: str | None = None
    bootstrap_template_id: str | None = None
    created_at: str = field(default_factory=_now_iso)
    last_started_at: str | None = None
    last_stopped_at: str | None = None
    last_sync_at: str | None = None
    running_time_hours: float = 0.0
    notes_path: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}

    @classmethod
    def from_dict(cls, data: dict) -> InstanceRecord:
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


@dataclass
class EventRecord:
    timestamp: str
    instance_name: str
    event_type: str  # imported | provisioned | started | stopped | synced
    status_before: str | None = None
    status_after: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}

    @classmethod
    def from_dict(cls, data: dict) -> EventRecord:
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


@dataclass
class QuotaResult:
    provider: str
    region: str
    scope: str
    resource: str
    limit: float
    usage: float
    available: float
    unit: str
    status: str = "unknown"  # ok | blocked | unknown
    reason: str | None = None
    template_id: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class VMTemplate:
    id: str
    provider: str
    project_or_account: str
    region: str
    zone: str
    machine_type: str
    gpu_type: str | None = None
    gpu_count: int = 0
    image_family: str | None = None
    disk_gb: int = 200
    disk_type: str = "pd-balanced"
    ssh_user: str | None = None
    bootstrap_template: str | None = None
    labels: dict[str, str] = field(default_factory=dict)
    notes_stub: str | None = None

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        if not d["labels"]:
            del d["labels"]
        return {k: v for k, v in d.items() if v is not None}

    @classmethod
    def from_dict(cls, data: dict) -> VMTemplate:
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


@dataclass
class BootstrapTemplate:
    id: str
    description: str
    applies_to: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    verification_commands: list[str] = field(default_factory=list)
    notes_seed: str | None = None

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        return {k: v for k, v in d.items() if v is not None}

    @classmethod
    def from_dict(cls, data: dict) -> BootstrapTemplate:
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)
