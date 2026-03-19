"""Registry management for cloudvm — atomic load/save of instance records."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from cloudvm.config import ensure_state_dirs, events_dir, registry_path
from cloudvm.models import EventRecord, InstanceRecord, _now_iso


def _load_raw(path: Path) -> dict:
    if not path.exists():
        return {"instances": {}}
    return json.loads(path.read_text())


def _save_atomic(path: Path, data: dict) -> None:
    """Write data to path atomically via temp file + rename."""
    ensure_state_dirs()
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_registry() -> dict[str, InstanceRecord]:
    raw = _load_raw(registry_path())
    instances = {}
    for name, data in raw.get("instances", {}).items():
        instances[name] = InstanceRecord.from_dict(data)
    return instances


def save_registry(instances: dict[str, InstanceRecord]) -> None:
    data = {"instances": {name: inst.to_dict() for name, inst in instances.items()}}
    _save_atomic(registry_path(), data)


def get_instance(name: str) -> InstanceRecord | None:
    return load_registry().get(name)


def upsert_instance(instance: InstanceRecord) -> None:
    instances = load_registry()
    instances[instance.name] = instance
    save_registry(instances)


def remove_instance(name: str) -> bool:
    instances = load_registry()
    if name not in instances:
        return False
    del instances[name]
    save_registry(instances)
    return True


def accumulate_running_time(instance: InstanceRecord) -> InstanceRecord:
    """Add elapsed running time to running_time_hours if instance was RUNNING with a last_started_at."""
    if instance.status == "RUNNING" and instance.last_started_at:
        started = datetime.fromisoformat(instance.last_started_at)
        now = datetime.now(UTC)
        delta_hours = (now - started).total_seconds() / 3600
        instance.running_time_hours += delta_hours
        instance.last_started_at = None
    return instance


def log_event(
    instance_name: str,
    event_type: str,
    status_before: str | None = None,
    status_after: str | None = None,
) -> None:
    """Append an event to the instance's JSONL event log."""
    ensure_state_dirs()
    event = EventRecord(
        timestamp=_now_iso(),
        instance_name=instance_name,
        event_type=event_type,
        status_before=status_before,
        status_after=status_after,
    )
    path = events_dir() / f"{instance_name}.jsonl"
    with open(path, "a") as f:
        f.write(json.dumps(event.to_dict()) + "\n")
