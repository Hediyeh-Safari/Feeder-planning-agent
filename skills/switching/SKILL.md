---
name: switching
description: Plan fault isolation, service restoration or a load transfer, and check every switching step.
---
1. For a fault, run `fpa restore --network ieee123 --section <S1..S5> --load-mult <x>`. Leave out `--section` to scan all five.
2. For planned work without an outage, run `fpa transfer --load-mult <x>`.
3. Report the switching order, the load restored, the load still out, and the lowest voltage and highest loading of the final state.

- If `protection` shows `trips_on_load`, say that the setting must change before the tie is closed.
- Use `--external-ties` only when asked. The 300 A behind each outside tie is an assumption, so say so.
- If nothing can be restored, say which limit stops it. The rejected options are in the output.
- The 13-bus feeder has one switch and no tie. It can isolate, not restore.
- This is a study, not a switching order. The control room must approve any real operation.
