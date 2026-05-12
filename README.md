# OSPF Optimizer - Dynamic OSPF Cost Adjustment

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![FRRouting](https://img.shields.io/badge/FRRouting-latest-orange.svg)](https://frrouting.org/)

## Overview

OSPF Optimizer dynamically adjusts OSPF costs in FRRouting (FRR) networks based on live metrics:

- Bandwidth utilization
- Latency
- Packet loss

The project is designed to run against GNS3 topologies that use FRR Docker containers.

## Requirements

- Python 3.8+
- Docker Engine
- GNS3 (with the project topology loaded)
- FRRouting containers (FRR images in GNS3)

## Local Setup

1. Clone or open the project directory.
2. Create and activate a virtual environment.
3. Install Python dependencies.

```bash
cd ~/OSPF_Optimizer
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Run Locally (Step-by-Step)

1. Start GNS3 and open the topology project.
2. Start all routers (ABR1/ABR2/ABR3/R1/R2/R3/R4).
3. Verify the containers are running:

```bash
docker ps
```

4. Detect containers and update the config:

```bash
python3 auto_start.py --detect-only
```

5. Start the optimizer with the web dashboard:

```bash
python3 auto_start.py --web --port 8080
```

6. Open the dashboard in your browser:

```
http://localhost:8080
```

## Common Commands

Run a single optimization cycle:

```bash
python3 ospf_optimizer.py --once
```

Dry-run without applying changes:

```bash
python3 auto_start.py --dry-run --verbose
```

Simulation mode (no real router changes):

```bash
python3 ospf_optimizer.py --simulation --once
```

## FRR Verification (Examples)

```bash
docker exec GNS3.ABR1.<id> vtysh -c "show ip ospf neighbor"
docker exec GNS3.ABR1.<id> vtysh -c "show ip ospf interface"
docker exec GNS3.ABR1.<id> vtysh -c "show ip route ospf"
```

## Troubleshooting

- If container names change after restarting GNS3, run:

```bash
python3 auto_start.py --detect-only
```

- If you see `No such container`, the container name in `config/routers.yaml` is stale.
- If you see `vtysh.conf` missing or `ospfd is not running`, ensure FRR daemons are enabled.

## Documentation

See `docs/Documentation.md` for a deeper walkthrough of the project and topology.

## License

MIT License. See [LICENSE](LICENSE).

