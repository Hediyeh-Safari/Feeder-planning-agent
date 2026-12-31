---
name: event-reconstruction
description: Rebuild an outage from SCADA, device, meter and operator records, find the fault, and list what is wrong with the data.
---
1. Run `fpa event --network ieee123`. For other records, add `--folder <path>` with the same file names and columns as `data/events/`.
2. Report the data problems first (`issues`), then the clock correction, the timeline, the likely fault places and the trip time check.
3. Give the whole `candidates` list. Never name one bus as the answer when more than one is listed.

- The sample records are synthetic. Say so every time you use them.
- Never open `truth.json` before you report. It is only for scoring.
- A questioned phase label or a different time dial is a reason for a field check, not a fact.
- Keep the original files. Corrections belong in the output.
- Before any study on a changed model, run the model-qa skill.
