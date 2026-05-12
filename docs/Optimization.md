# OSPF Optimization - How It Works

This document explains the optimization logic used by this project. It focuses on the decision flow: how metrics are collected, how costs are computed, and how changes are applied.

## 1) Inputs and Configuration

All runtime parameters come from [config/routers.yaml](../config/routers.yaml):

- Routers and interfaces
- Monitored links
- Thresholds for latency, bandwidth, and packet loss
- Cost factors (base cost, min/max, weights)
- Minimum change threshold

Key fields:
- `monitored_links`: list of links to optimize
- `cost_factors.base_cost`: starting point for cost calculation
- `cost_factors.min_cost` / `max_cost`: hard limits
- `cost_factors.min_change_threshold`: avoids tiny updates
- `cost_factors.multipliers`: weights for bandwidth/latency/loss
- `thresholds`: low/medium/high/critical boundaries

## 2) Metric Collection (Per Link)

For each monitored link, the optimizer collects:

1) Interface stats on the source router
- Uses `/proc/net/dev` to read rx/tx counters.
- Calculates utilization from the delta between two samples.
- Defaults to 100 Mbps (100,000,000 bps) as link capacity.

2) Latency, loss, and jitter
- Uses `ping` from the source router to the destination IP.
- Parses:
  - Average latency (ms)
  - Packet loss (%)
  - Jitter (approx. from mdev or min/max spread)

3) Current OSPF cost
- Uses `vtysh` to read the current interface OSPF cost.

If a ping fails, the collector returns a high latency and loss (e.g., 999 ms, 100% loss), which drives the cost up.

## 3) Cost Calculation

The optimizer supports several strategies, with `composite` as default:

- `bandwidth` only
- `latency` only
- `composite` (bandwidth + latency + loss)

### Composite formula

The implementation computes a factor for each metric and combines them:

- Bandwidth factor: grows as utilization crosses thresholds
- Latency factor: grows as latency crosses thresholds
- Packet loss factor: heavy penalty when loss is high

Final formula:

```
composite_factor =
    bw_factor * bandwidth_weight +
    latency_factor * latency_weight +
    loss_factor * packet_loss_weight

cost = base_cost * composite_factor
cost = clamp(cost, min_cost, max_cost)
```

The weights are read from `cost_factors.multipliers`.

## 4) Decision to Update

After computing the new cost, the optimizer checks:

- `abs(new_cost - current_cost) >= min_change_threshold`

If the change is below the threshold, no update is applied.

### Oscillation protection

The optimizer keeps a short history per link and blocks updates that appear to oscillate (up/down repeatedly). If detected, it skips the update even if the threshold is met.

## 5) Applying the Change

If a link is marked for update:

- The optimizer calls `vtysh` on the source router.
- It enters interface configuration and applies:
  - `ip ospf cost <new_cost>`

This updates OSPF costs on the live topology.

## 6) Execution Modes

- One-shot: run a single cycle and exit (`--once`).
- Continuous: loop every N seconds (`--interval` or default 60s).
- Dry run: compute and show changes without applying them (`--dry-run`).

## 7) Typical Flow (Summary)

1) Load config
2) Build monitored link list
3) Collect metrics per link
4) Compute new costs (strategy)
5) Filter with thresholds and oscillation checks
6) Apply changes via `vtysh`
7) Repeat (if continuous)

## 8) Where It Lives in Code

- Metrics: [src/metrics_collector.py](../src/metrics_collector.py)
- Cost calculation: [src/cost_calculator.py](../src/cost_calculator.py)
- Orchestration: [ospf_optimizer.py](../ospf_optimizer.py)

If you want, I can add examples with real numbers from your logs to show how a cost is calculated step-by-step.