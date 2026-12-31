---
name: protection
description: Check whether relays, reclosers and fuses see, clear and coordinate for every fault, and what a DER changes.
---
1. Run `fpa protection --network <...>` for devices, settings and the checks at each bus.
2. If bolted faults clear too slowly, run `fpa protection-options --network <...>`.
3. For a DER, run `fpa der-protection --network <...> --buses <bus> [--kw <size>] [--kinds inverter synchronous]`. Without `--kw` it uses the DER limit from the `hosting-capacity` skill.

- Say that the devices and settings are a design example: the IEEE feeders have no published protection.
- Report what fails, not only what passes. High-resistance ground faults are often not detected.
- For a DER, give the type. An inverter and a synchronous generator behave very differently.
- `backfeed_trips` lists devices that can trip on current from the DER. The usual next step is a directional element, which this study does not model.
- Fuse curves are approximate. Do not use the times as final settings. A qualified protection engineer must review them.
