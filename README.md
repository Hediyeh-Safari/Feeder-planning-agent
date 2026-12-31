# Feeder Planning Agent

Distribution planning studies packaged as skills an AI agent can run. The language model only chooses which study to run and explains the result. **Every electrical number comes from an OpenDSS solution.**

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
fpa hosting --network ieee13 --buses 675 680
fpa report          # writes reports/feeder_planning.md
```

Each command prints JSON. The files in `skills/` tell an agent when to run each study, what to report, and when to stop. Claude Code finds them through `.claude/skills`.

## What the first study shows

- **The models match IEEE.** Largest voltage difference: 0.0013 pu on the 13-bus feeder and 0.0005 pu on the 123-bus feeder. The check also turned up two line lengths in the OpenDSS file that differ from the IEEE data. See [validation](docs/VALIDATION.md).
- **The 123-bus feeder is overloaded as published.** Its first four sections run at 105% to 119% of the IEEE conductor rating. Rebuilding 1,200 ft clears it. A capacitor or a 320 kW load transfer does not.
- **Size limits for DER depend on the bus.** On the 13-bus feeder, bus 675 takes about 1.9 MW before a cable reaches its rating. Bus 680 takes 2.5 MW before the voltage step on a trip exceeds 4%. On the 123-bus feeder, 11 sampled buses range from 5.1 MW next to the source (bus 149) to 1.3 MW at the end of a cable branch (bus 66). On either feeder, a DER above about 1.2 MW sends power back through the substation at minimum load.

![Hosting capacity, IEEE 123-bus](reports/hosting_capacity_ieee123.png)

Full results: [feeder planning report](reports/feeder_planning.md).

## Limits

- The feeders are public IEEE test systems, not utility data.
- Minimum load is assumed to be 35% of peak until the forecasting study replaces it.
- Criteria are in [`config/criteria.yaml`](config/criteria.yaml), each with its source or marked as an assumption.
- Results are for screening and need review by a qualified engineer.

MIT license. The network files are under the BSD license in `networks/`.
