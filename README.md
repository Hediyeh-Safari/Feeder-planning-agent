# Feeder Planning Agent

Distribution planning studies packaged as skills an AI agent can run. The language model only chooses which study to run and explains the result. **Every electrical number comes from an OpenDSS solution.**

**[Open the interactive report](https://hediyeh-safari.github.io/Feeder-planning-agent/)**: both feeders, every bus. [Step 1](https://hediyeh-safari.github.io/Feeder-planning-agent/) covers voltage, line loading and DER limits. [Step 2](https://hediyeh-safari.github.io/Feeder-planning-agent/protection.html) covers fault currents and protection. [Step 3](https://hediyeh-safari.github.io/Feeder-planning-agent/switching.html) plays the switching after a fault. [Step 4](https://hediyeh-safari.github.io/Feeder-planning-agent/forecast.html) forecasts real Ontario load and adds solar for a full year. [Step 5](https://hediyeh-safari.github.io/Feeder-planning-agent/cia.html) checks sample connection requests against Ontario rules. [Step 6](https://hediyeh-safari.github.io/Feeder-planning-agent/events.html) rebuilds an outage from messy synthetic records. Each report has a table that says which numbers are published, which are calculated here, and which are our own choice.

![IEEE 123-bus feeder: DER limit at each bus](reports/map_ieee123.png)

<p align="center"><img src="reports/map_ieee13.png" width="560" alt="IEEE 13-bus feeder: DER limit at each bus"></p>

Each blue dot is one connection point. Darker means a larger DER fits there before a voltage, rating, trip or unbalance limit is reached.

| Study | Question it answers | Status |
|---|---|---|
| Model QA | Is this model fit to study? | done |
| Load flow and criteria | Where are voltage or ratings violated? | done |
| Fix comparison | Which fix clears the violations at peak and at minimum load? | done |
| Hosting capacity | How much DER fits at each bus, and what stops it? | done |
| Short circuit and protection | What trips for a fault at any bus, and does a new DER upset it? | done |
| Contingency and switching | If a section fails, who gets power back, and by which switches? | done |
| Load and solar forecast | What will tomorrow's load be, and how often is a limit reached in a year? | done |
| Ontario DER connection assessment | Can this solar or battery site connect, and which rule says so? | done |
| Event reconstruction | What happened in an outage, where was the fault, and which records are wrong? (synthetic records) | done |

## Run it

```bash
pip install -e ".[dev]"
pytest -q
fpa qa --network ieee123
fpa loadflow --network ieee123
fpa fixes --network ieee123
fpa hosting --network ieee123 --buses all
fpa protection --network ieee123
fpa der-protection --network ieee13 --buses 632 675
fpa restore --network ieee123 --section S2 --load-mult 0.7
fpa report          # writes reports/ and docs/index.html
fpa report --study protection   # writes reports/protection.md and docs/protection.html
fpa report --study switching    # writes reports/switching.md and docs/switching.html
pip install -e ".[forecast]"
fpa report --study forecast     # downloads public load and weather data, writes reports/forecast.md and docs/forecast.html
fpa cia examples/applications/001-solar-2500.yaml --draft
fpa report --study cia          # writes reports/cia.md, one draft per application, and docs/cia.html
fpa event --network ieee123
fpa report --study events       # writes reports/events.md and docs/events.html
```

### Ask in plain words

```bash
pip install -e ".[agent]"
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
fpa ask "Section S2 of the 123-bus feeder fails at 70% load. Who gets power back?"
```

Claude (`claude-opus-5-6`) reads the skill files, picks the studies and explains the results. [`agent.py`](src/fpa/agent.py) then checks the answer:

1. It looks for every number in the answer in the study results, the question and the skill files. Rounding and a change of unit, such as kW to MW, are allowed.
2. A number it cannot find goes back to the model once.
3. If it is still there, the answer is printed with a warning and exit code 3.

`--trace run.json` saves every study call with its result. The check proves that a number exists in a result. It does not prove that the sentence around it is right, and it does not see numbers written as words. The tests replace the model with a scripted one and run the real studies, so they cost nothing. The agent has not been tested with the live model in this repository. Opus 5.6 needs 30-day data retention on the API account.

### Skills

Each `fpa` study command prints JSON. The files in `skills/` tell an agent when to run each study, what to report, and when to stop. Claude Code finds them through `.claude/skills`.

## What the first study shows

- **The models match IEEE.** Largest voltage difference: 0.0013 pu on the 13-bus feeder and 0.0005 pu on the 123-bus feeder. The check also turned up two line lengths in the OpenDSS file that differ from the IEEE data. See [validation](docs/VALIDATION.md).
- **The 123-bus feeder is overloaded as published.** Its first four sections run at 105% to 119% of the IEEE conductor rating. Rebuilding 1,200 ft clears it. A capacitor or a 320 kW load transfer does not.
- **Size limits for DER depend on the bus.** All 141 medium-voltage connection points were studied, 13 on one feeder and 128 on the other. On the 123-bus feeder the limit runs from 0.24 MW at a single-phase branch end (bus 85) to 5.1 MW next to the source (bus 149). On three-phase buses the voltage step when the DER trips is the most common limit; on single-phase branches it is the wire rating.
- **Reverse flow comes first.** On either feeder, a DER above about 1.2 MW sends power back through the substation at minimum load.

Full results: [feeder planning report](reports/feeder_planning.md). Tables: [13-bus](reports/hosting_capacity_ieee13.csv), [123-bus](reports/hosting_capacity_ieee123.csv).

## What the second study shows

![IEEE 123-bus feeder: fault current and protection devices](reports/fault_map_ieee123.png)

The IEEE feeders have no published protection, so the relay, reclosers and fuses are a design example. Their rules and sources are in [`config/criteria.yaml`](config/criteria.yaml).

- **The fault currents match IEEE.** 1,717 published values were compared. The largest difference is 0.23% on the 13-bus feeder and 1.52% on the 123-bus feeder.
- **Bolted faults are seen and coordinated at every bus, but some clear slowly.** On the 123-bus feeder, 14 of 127 buses take more than 2 seconds, up to 5.5 s. Reclosers at 13-152 and 18-21 bring all of them under 2 s.
- **Most 20 ohm ground faults are missed.** They draw only about 120 A, which is less than load. Protection detects them at 37 of 127 buses, and at none of the 12 on the 13-bus feeder.
- **Protection can set a lower DER limit than voltage or ratings.** On the 123-bus feeder, 27 of 67 three-phase buses keep their step 1 size with an inverter, and 5 of 67 with a synchronous generator.
- **The operating times hold up.** Five faults replayed in OpenDSS's own time simulation agree within 2 milliseconds.

![Fuse, recloser and relay curves](reports/coordination_ieee123.png)

Full results: [protection report](reports/protection.md). Tables: faults on the [13-bus](reports/faults_ieee13.csv) and [123-bus](reports/faults_ieee123.csv) feeders, DER effect on the [13-bus](reports/der_protection_ieee13.csv) and [123-bus](reports/der_protection_ieee123.csv) feeders.

## What the third study shows

![Restoring power after a fault in section S2](reports/restoration_s2.gif)

- **One tie restores most healthy load.** After a fault in section S2 at 70% load, closing SW7 brings back all 998 kW of healthy load behind the fault, with the lowest voltage at 0.955 pu.
- **At full peak it just fails.** The first line section would reach 100.7% and bus 71 would fall to 0.936 pu, so only 320 of 1,425 kW can come back. The line rebuild from step 1 removes this limit.
- **Protection must follow the switching.** From 80% load, the recloser at 18-135 carries more than its step 2 setting allows. The setting has to change before the tie closes.
- **The 13-bus feeder has no way around.** It has one switch and no tie. A fault beyond the switch leaves 1,013 kW out. A fault anywhere else leaves all 3,466 kW out.

Full results: [switching report](reports/switching.md) and [all cases](reports/restoration_ieee123.csv).

## What the fourth study shows

![Day-ahead forecast in the peak week](reports/forecast_peak_week.png)

The load is real: hourly data from one postal area next to Toronto Pearson airport, published by the Ontario system operator (IESO). It is scaled to the IEEE feeders, which come with no yearly data.

- **The forecast beats a simple guess.** Over 12 months the model had never seen, its average error is 3.3%, against 7.2% for repeating yesterday. This assumes a perfect weather forecast. With no weather forecast at all it is 6.2%.
- **It is too low in heat waves.** At the yearly peak it missed by 9.6%. Planning on the upper edge of its range catches 57 of the 63 overload hours.
- **The 35% minimum load in step 1 was too high.** The real figure is 22%, at night. A generator that runs at any hour can be about 0.8 MW before power flows back, not 1.2 MW. For solar alone the limit is about 1.3 MW.
- **The step 3 restoration plan works 98.3% of the year** as set today, and 99.6% with a higher recloser setting.

![Average May day with 0 to 4 MW of solar](reports/duck_curve.png)

Full results: [forecast report](reports/forecast.md).

## What the fifth study shows

A solar or battery site in Ontario needs a connection impact assessment. The tool sorts the application, runs each check in OpenDSS and drafts the assessment. Every check names its rule: the OEB connection procedures (version 3, May 2026) or the Hydro One requirements (March 2026). The four applications are made up.

| Request | Result |
|---|---|
| 2,500 kW solar at bus 83, 123-bus | Not acceptable as asked: voltage reaches 1.065 pu, above 1.06. It passes at 1,760 kW, or at full size if it absorbs reactive power at 0.95 power factor |
| 500 kW battery at bus 675, 13-bus | Can connect with conditions. One is not to charge at peak, which would load cable 692-675 to 107% |
| 25 kW solar at bus 85, 123-bus | Can connect. It fits the suggested 30-day simplified assessment |
| 400 kW solar at bus 66, 123-bus | Goes back to the applicant: no engineer's stamp and no protection philosophy |

![How much of each limit the 2,500 kW request uses](reports/cia_limits.png)

The tool never approves a site. Each draft ends with a list for the engineer. Full results: [assessment report](reports/cia.md), [sample draft](reports/cia/DEMO-001.md). Rules: [`config/ontario_rules.yaml`](config/ontario_rules.yaml).

## What the sixth study shows

**The event records are synthetic.** OpenDSS made two outages, one on each feeder, and mistakes were planted in the records on purpose. The tool rebuilds each outage without seeing the true story.

![Clock correction and outage on the 123-bus feeder](reports/event_ieee123.png)

- **The clock was wrong.** The recloser log was 43.8 s behind the substation, give or take 0.4 s. The planted error was 43.6 s.
- **The fault was found.** The tool listed bus 87 first and bus 80 second. The fault was at bus 87.
- **The model did not match the field.** The recloser tripped in 0.96 s, not 0.66 s. A time dial of 1.3 fits, not the 0.9 in the model, and 1.3 was planted.
- **It is not perfect.** It questioned one good phase label on the 123-bus feeder and missed one wrong label on the 13-bus feeder.
- **In a blind test of 60 random faults on each feeder,** the right bus was always on the list. It came first in 87% of cases on the 13-bus feeder and 52% on the 123-bus feeder, where parallel branches look alike.

Full results: [event report](reports/events.md), [blind test table](reports/blind_test.csv).

## On a real utility feeder, I would change

- Take minimum load from the feeder's own meters, because it sets the reverse-flow limit.
- Use the utility's own voltage, rating and contingency criteria.
- Add existing and queued DER, which use up capacity.
- Use the utility's own devices, settings and manufacturer curves.

## Limits

- The feeders are public IEEE test systems, not utility data. The event records and the connection requests are made up.
- Steps 1 to 3 assume a minimum load of 35% of peak. Step 4 finds 22% in real data and shows what changes.
- Criteria are in [`config/criteria.yaml`](config/criteria.yaml), each with its source or marked as an assumption.
- Results are for screening and need review by a qualified engineer.

MIT license. The network files are under the BSD license in `networks/`.
