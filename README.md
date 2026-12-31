# Feeder Planning Agent

Distribution planning studies packaged as skills an AI agent can run. The language model only chooses which study to run and explains the result. **Every electrical number comes from an OpenDSS solution.**

**[Open the interactive report](https://hediyeh-safari.github.io/Feeder-planning-agent/)**: both feeders, every bus, with voltage, line loading and DER limits.

![IEEE 123-bus feeder: DER limit at each bus](reports/map_ieee123.png)

<p align="center"><img src="reports/map_ieee13.png" width="560" alt="IEEE 13-bus feeder: DER limit at each bus"></p>

Each blue dot is one connection point. Darker means a larger DER fits there before a voltage, rating, trip or unbalance limit is reached.

| Study | Question it answers | Status |
|---|---|---|
| Model QA | Is this model fit to study? | done |
| Load flow and criteria | Where are voltage or ratings violated? | done |
| Fix comparison | Which fix clears the violations at peak and at minimum load? | done |
| Hosting capacity | How much DER fits at each bus, and what stops it? | done |
| Short circuit and protection | | next |
| Contingency and switching | | planned |
| Load and DER forecasting | | planned |
| Ontario DER connection assessment | | planned |
| Event reconstruction | | planned |

## Run it

```bash
pip install -e ".[dev]"
pytest -q
fpa qa --network ieee123
fpa loadflow --network ieee123
fpa fixes --network ieee123
fpa hosting --network ieee123 --buses all
fpa report          # writes reports/ and docs/index.html
```

Each command prints JSON. The files in `skills/` tell an agent when to run each study, what to report, and when to stop. Claude Code finds them through `.claude/skills`.

## What the first study shows

- **The models match IEEE.** Largest voltage difference: 0.0013 pu on the 13-bus feeder and 0.0005 pu on the 123-bus feeder. The check also turned up two line lengths in the OpenDSS file that differ from the IEEE data. See [validation](docs/VALIDATION.md).
- **The 123-bus feeder is overloaded as published.** Its first four sections run at 105% to 119% of the IEEE conductor rating. Rebuilding 1,200 ft clears it. A capacitor or a 320 kW load transfer does not.
- **Size limits for DER depend on the bus.** All 141 medium-voltage connection points were studied, 13 on one feeder and 128 on the other. On the 123-bus feeder the limit runs from 0.24 MW at a single-phase branch end (bus 85) to 5.1 MW next to the source (bus 149). On three-phase buses the voltage step when the DER trips is the most common limit; on single-phase branches it is the wire rating.
- **Reverse flow comes first.** On either feeder, a DER above about 1.2 MW sends power back through the substation at minimum load.

Full results: [feeder planning report](reports/feeder_planning.md). Tables: [13-bus](reports/hosting_capacity_ieee13.csv), [123-bus](reports/hosting_capacity_ieee123.csv).

## On a real utility feeder, I would change

- Replace the 35% minimum load with metered data, because it sets the reverse-flow limit.
- Use the utility's own voltage, rating and contingency criteria.
- Add existing and queued DER, which use up capacity.
- Check protection before calling any DER size acceptable.

## Limits

- The feeders are public IEEE test systems, not utility data.
- Minimum load is assumed to be 35% of peak until the forecasting study replaces it.
- Criteria are in [`config/criteria.yaml`](config/criteria.yaml), each with its source or marked as an assumption.
- Results are for screening and need review by a qualified engineer.

MIT license. The network files are under the BSD license in `networks/`.
