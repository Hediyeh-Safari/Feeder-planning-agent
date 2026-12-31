---
name: hosting-capacity
description: Find how much DER a three-phase bus can take, and which criterion stops it.
---
Run `fpa hosting --network <...> [--buses 675 680] --min-load-mult <y> [--pf 0.95]`.

- Give the limit together with the criterion that sets it.
- Give both answers: with no reverse flow at the substation, and with it allowed. The first is usually just the minimum load.
- Minimum load drives the result. Say whether it was metered or assumed.
- This is a screen for one DER at a time, not a connection impact assessment.
