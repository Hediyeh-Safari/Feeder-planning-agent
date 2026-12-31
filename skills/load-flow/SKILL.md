---
name: load-flow
description: Solve a feeder at a given load level and list planning-criteria violations.
---
1. Run the `model-qa` skill first.
2. Run `fpa loadflow --network <...> --load-mult <x> [--profile <name>]`.
3. Report lowest and highest voltage with their buses, highest loading, losses, and each violation with its value and limit.

Name the criteria profile you used; limits and their sources are in `config/criteria.yaml`. Quote numbers exactly as returned. If the command fails, report the error, not an estimate.
