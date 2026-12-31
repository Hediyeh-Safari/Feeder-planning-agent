---
name: fix-comparison
description: Compare fixes for voltage or loading violations by re-solving the feeder with each one.
---
1. Use after `load-flow` has found a violation.
2. Run `fpa fixes --network <...> --load-mult <x> --min-load-mult <y>`.
3. Present every option, including "do nothing", with violations at peak and at minimum load.

- `recommended: null` means nothing tested clears every violation. Say that. Do not promote the best of them.
- A load transfer is only half studied: the receiving feeder has not been checked.
- There are no cost figures. Do not invent any.
