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
        (O, "Minimum load is 35% of peak", "No metered data comes with these feeders"),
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
}


def rows(step: str) -> list[tuple[str, str, str]]:
    return STEPS[step]


def markdown(step: str) -> list[str]:
    return ["## Where does each number come from?", "", "| Type | What | Source |", "|---|---|---|"] + [f"| {a} | {b} | {c} |" for a, b, c in STEPS[step]] + [""]


def html(step: str) -> str:
    body = "".join(f"<tr><td><b class='tag {a.split()[0].lower()}'>{a}</b></td><td>{escape(b)}</td><td>{escape(c)}</td></tr>" for a, b, c in STEPS[step])
    return ("<section id='sources'><h2>Where does each number come from?</h2><p>Three kinds: published by others, calculated here, and chosen for this project.</p>"
            f"<div class='scroll card'><table class='src'><tr><th>Type</th><th>What</th><th>Source</th></tr>{body}</table></div></section>")
