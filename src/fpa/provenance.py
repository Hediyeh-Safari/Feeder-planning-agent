"""Where each number comes from: published by someone else, calculated here, or chosen for this project."""
from html import escape

P, C, O = "Published", "Calculated", "Our choice"
NETWORK = (P, "Lines, loads, switches and regulators", "IEEE PES test feeders 13 and 123, OpenDSS files in networks/")
STEPS = {
    "planning": [
        NETWORK,
        (P, "Voltages and losses used as the check", "IEEE test feeder documents, stored in data/published/*_voltages.csv"),
        (P, "Voltage band 0.94 to 1.06 pu, 4% voltage step, 2% unbalance", "Hydro One DER Technical Interconnection Requirements, March 2026"),
        (P, "Line and cable ratings", "Conductor tables in the IEEE documents"),
        (C, "Every voltage, loading, loss and DER limit", "OpenDSS, by fpa loadflow, fpa fixes and fpa hosting"),
        (O, "Minimum load is 35% of peak", "No metered data comes with these feeders. Step 4 checks this against real Ontario load and finds 22%"),
        (O, "Which fixes to compare, and their sizes", "Typical options, tested by solving the feeder again"),
    ],
    "protection": [
        NETWORK,
        (P, "1,717 fault currents used as the check", "IEEE short-circuit test case, stored in data/published/*_faults.csv"),
        (P, "Source impedance", "Kersting and Shirek, Short Circuit Analysis of IEEE Test Feeders, 2012, eq. 15"),
        (P, "20 ohm resistive fault", "IEEE short-circuit test case"),
        (P, "Pickup rules: 2 x load, 50% of load for ground, 1.5 x margin", "GE, Distribution System Feeder Overcurrent Protection"),
        (P, "0.3 s between two devices", "USDA RUS Bulletin 1724E-102"),
        (P, "Inverter fault current, 1.4 x rated", "OEB DER Connection Procedures v3, Appendix A"),
        (P, "Relay curve", "IEEE C37.112 very inverse equation"),
        (C, "Every fault current", "OpenDSS, by fpa faults and fpa protection"),
        (C, "Every clearing time", "The current from OpenDSS, put into the relay or fuse curve. Five were replayed in OpenDSS time simulation"),
        (O, "Where the relay, reclosers and fuses are", "IEEE publishes no protection for these feeders"),
        (O, "2 s clearing target, 10% current cut flag, 12.5 kA rating, fuse margin 1.5", "Project assumptions in config/criteria.yaml"),
        (O, "Synchronous machine reactance 0.2 pu", "Typical value, an assumption"),
        (O, "Fuse curve", "The approximate T-link curve built into OpenDSS, not a manufacturer curve"),
    ],
    "switching": [
        NETWORK,
        (P, "Switch places, and which are normally open", "IEEE 123-bus switch table and 13-bus feeder data"),
        (P, "Voltage band and line ratings", "Same as step 1"),
        (C, "Which sections can be picked up", "Every switch combination with up to two closings and one opening, by fpa restore"),
        (C, "Voltage, loading and load served after each step", "OpenDSS, solved again after every switching action"),
        (O, "Which device trips first", "The step 2 relay and reclosers, a design example"),
        (O, "300 A for a tie to another feeder", "IEEE publishes nothing behind these ties. They are off in the main results"),
        (O, "Load levels of 50% to 100% of peak", "Chosen to show where restoration stops working"),
    ],
    "forecast": [
        NETWORK,
        (P, "Hourly load, October 2022 to September 2026", "IESO, Hourly Electricity Consumption by Forward Sortation Area, area L4T. Downloaded by the code, not stored here"),
        (P, "Air temperature and solar irradiance", "NASA POWER, MERRA-2 and CERES SYN1deg, from the AWS open data copy"),
        (P, "Temperature check", "NOAA hourly observations at Toronto Pearson, 2014 to August 2025: average hourly difference 1.95 C, correlation 0.985"),
        (P, "Shifting weather years by up to 7 days", "IESO, Demand Forecast Methodology, 2025 Annual Planning Outlook, s. 3.5.1.1"),
        (C, "Load and solar forecasts, and their errors", "Gradient boosting model, tested on 12 months it never saw, by fpa forecast"),
        (C, "PV output", "pvlib, from irradiance and temperature"),
        (C, "Loading, reverse flow and losses in every hour", "OpenDSS, 8,760 solutions for each amount of PV"),
        (O, "This postal area stands for the feeder", "Next to the airport weather station, with a steady number of customers. Its highest hour is set equal to the IEEE peak load"),
        (O, "PV tilt, direction, DC/AC ratio and losses", "Typical values in config/criteria.yaml"),
        (O, "PV amounts from 0 to 4 MW", "Chosen to show where reverse flow starts and grows"),
    ],
    "cia": [
        NETWORK,
        (P, "Size classes, time limits, application contents", "OEB DER Connection Procedures, version 3, May 1, 2026, s. 5.1, 5.5, 5.6, 6.1, Appendices B and E"),
        (P, "Voltage, unbalance, voltage step, power factor, ratings, monitoring", "Hydro One DER Technical Interconnection Requirements, DP-12-001 R0, March 2026, s. 2.1.4, 2.1.19 and 2.2.2"),
        (P, "When transfer trip is needed", "Hydro One presentation to the OEB DER Connections working group, August 22, 2022. Older than the other sources, so confirm it"),
        (C, "Every voltage, loading and power flow", "OpenDSS at light load and peak load, with and without the site, by fpa cia"),
        (C, "Fault current and protection", "The step 2 model, run for this site"),
        (C, "Largest size that passes", "Search to the nearest 10 kW, all checks solved again each time"),
        (O, "The four applications", "Made up for this demonstration"),
        (O, "Light load of 32% of peak for solar, 22% for batteries", "Measured in step 4 on real Ontario load, then used for these feeders"),
        (O, "4% limit when the whole site trips", "Stricter than the Hydro One rule, which covers the largest unit connecting"),
        (O, "12.5 kA equipment rating, 10% cut in fault current", "Project assumptions from step 2"),
    ],
    "events": [
        NETWORK,
        (P, "Relay curve", "IEEE C37.112 very inverse equation, as in step 2"),
        (C, "Currents, voltages and power in the records", "OpenDSS, then noise and mistakes were added"),
        (C, "Clock error, timeline, fault place and trip time check", "From the record files only, by fpa event"),
        (C, "Blind test results", "60 random faults on each feeder, and 8 random days of meter data"),
        (O, "Both outages and all records", "Synthetic. Made for this project, with fixed random seeds"),
        (O, "The mistakes planted in the records", "Typical record problems, chosen by us and listed in truth.json"),
        (O, "Reclosing after 5 and 15 seconds", "Assumption. IEEE publishes no reclosing data for these feeders"),
        (O, "Noise: 1% and 0.5 degree on fault phasors, up to 20% on each load", "Assumption"),
        (O, "When a place stays on the list", "Mismatch up to 1.5 times the best one, plus 1%"),
    ],
}


def rows(step: str) -> list[tuple[str, str, str]]:
    return STEPS[step]


def markdown(step: str) -> list[str]:
    return ["## Where does each number come from?", "", "| Type | What | Source |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in STEPS[step]] + [""]


def html(step: str) -> str:
    body = "".join(f"<tr><td><b class='tag {a.split()[0].lower()}'>{a}</b></td><td>{escape(b)}</td><td>{escape(c)}</td></tr>" for a, b, c in STEPS[step])
    return ("<section id='sources'><h2>Where does each number come from?</h2><p>Three kinds: published by others, calculated here, and chosen for this project.</p>"
            f"<div class='scroll card'><table class='src'><tr><th>Type</th><th>What</th><th>Source</th></tr>{body}</table></div></section>")
