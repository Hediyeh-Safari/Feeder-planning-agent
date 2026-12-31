---
name: hosting-capacity
description: Find how much DER each bus can take, and which criterion stops it.
---
Run `fpa hosting --network <...> [--buses 675 680 | --buses all] --min-load-mult <y> [--pf 0.95]`.

- `--buses all` studies every medium-voltage bus. A single-phase or two-phase bus gets a DER on the phases it has.
- Give the limit together with the criterion that sets it.
- Give both answers: with no reverse flow at the substation, and with it allowed. The first is usually just the minimum load.
- Minimum load drives the result. Say whether it was metered or assumed.
- This is a screen for one DER at a time, not a connection impact assessment.
