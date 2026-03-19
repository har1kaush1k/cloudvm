# cloudvm

CLI tool for managing cloud GPU VMs across GCP, AWS, and Azure.

GCP is fully implemented. AWS and Azure have quota querying support; lifecycle commands (provision, start, stop) are scaffolded for future implementation.

## Install

```bash
uv tool install -e .
```

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/). For GCP commands, you need `gcloud` CLI authenticated (`gcloud auth login`).

## Usage

### Import an existing VM

```bash
vm import gcp my-instance --zone us-west1-a --project my-project --purpose "CUDA dev"
```

### Manage VMs

```bash
vm status                # cached table of all registered VMs
vm status my-instance    # live query from cloud provider
vm start my-instance
vm stop my-instance      # accumulates running time
```

### SSH

Connects directly via `gcloud compute ssh` (handles key generation, metadata push, and connection automatically):

```bash
vm ssh my-instance           # connect
vm ssh my-instance --show    # print command and ~/.ssh/config snippet instead
```

### GPU quota search

Find GPU availability across providers and regions:

```bash
vm quota search a100 --count 2            # search all providers, all regions
vm quota search h100 --count 8 --region na # North America only
vm quota search l4 --provider gcp          # single provider
```

Supported GPUs: `h100`, `h100-mega`, `h200`, `b200`, `gb200`, `gb300`, `a100`, `a100-80gb`, `l4`, `l40s`, `t4`, `v100`, `a10g`, `p100`, `k80`, `tpu-v4`, `tpu-v5e`, `tpu-v5p`, `tpu-v6e`, `trainium`, `inferentia`

Results are categorized into available, insufficient quota, and needs request — with direct deep-links to the provider's quota console page pre-filtered to the exact metric and region.

Region groups: `na`, `eu`, `apac`, `sa`, `me`

### Quota commands

```bash
vm quota list gcp                          # regions from registered instances
vm quota list gcp --region us-west1        # specific region
vm quota list gcp --region eu              # all European regions
vm quota check --config gcp-l4-dev         # check template feasibility
```

### Templates

```bash
vm config list                  # show all templates (bundled + user)
vm config show gcp-l4-dev       # show template details
vm provision --config gcp-l4-dev --name new-vm
```

Bundled templates in `src/cloudvm/defaults/templates/` serve as starting points. User templates in `~/.config/vm/templates/` override defaults by `id`. Edit `project_or_account` and other fields to match your setup.

### Bootstrap

```bash
vm bootstrap show cuda-dev       # show bootstrap template
vm bootstrap run my-instance     # run bootstrap commands via SSH
```

### Notes

```bash
vm notes my-instance    # creates/opens per-VM notes file
```

## State

```
~/.config/vm/            templates and bootstrap configs
~/.local/state/vm/       registry, notes, event logs
```

Override paths with `VM_CONFIG_DIR` and `VM_STATE_DIR` environment variables.

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | Operational failure (provider error, I/O) |
| 2 | Validation failure (unknown instance/template, bad args) |
| 3 | Provider not implemented (AWS/Azure lifecycle) |
| 4 | Quota blocked |

## Development

```bash
uv sync
uv run pytest tests/ -v
uv run ruff check src/ tests/
```

## License

MIT
