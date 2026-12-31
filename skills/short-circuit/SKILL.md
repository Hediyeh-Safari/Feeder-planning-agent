---
name: short-circuit
description: Find the highest and lowest fault current at a bus, or check fault currents against the IEEE values.
---
1. Run the `model-qa` skill first.
2. Run `fpa faults --network <...> [--buses 675 680]`. To check the model, run `fpa validate-faults --network <...>`.
3. Report the highest bolted current with its fault type, the lowest current, and the fault resistance used for it.

- The interrupting rating in `config/criteria.yaml` is an assumption. Say so when you compare against it.
- Bus 610 is on a delta secondary and has no line-to-ground fault current.
- Quote numbers exactly as returned. If the command fails, report the error, not an estimate.
