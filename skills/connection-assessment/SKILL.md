---
name: connection-assessment
description: Screen a solar, battery or generator connection request in Ontario and draft its connection impact assessment (CIA).
---
1. Put the request in a YAML file like those in `examples/applications/`. Ask for any missing item. Never fill in a missing document or stamp yourself.
2. Run `fpa cia <file>`. For the draft document, add `--draft`.
3. Report the outcome first, then each check that is not met or is a condition, with its value, limit and rule.
4. If a check is not met, give the options from the output: absorbing reactive power, or a smaller site.

- Cite only the document and section in the output. `Our own assumption` is not a regulation, so say so.
- Stop at `incomplete`. Do not study an application that must go back to the applicant.
- Never say that a site is approved. The output is a draft, and `engineer_decides` lists what is left.
- The rules were read on December 31, 2026. Tell the user to check for newer versions.
- Other DER on the feeder is not included. Say so if the user mentions any.
