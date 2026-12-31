---
name: model-qa
description: Check a feeder model before any study. Use first, whenever a network is loaded or edited.
---
Run `fpa qa --network <ieee13|ieee123>`, then `fpa validate --network <...>` if a published solution exists.

- `usable: false` means stop. Report the errors and do not run other studies.
- Report warnings with the results they affect. A `missing_rating` means loading on that line was not checked.
- Never fill a gap silently. Say what is missing, what was assumed, and who should confirm it.
