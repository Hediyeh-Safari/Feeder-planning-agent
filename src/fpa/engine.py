"""Thin wrapper around OpenDSS. Every electrical quantity in this repo is read from here.

OpenDSS holds one active circuit per process, so a Feeder owns the engine until another is loaded.
Using a Feeder that has been displaced raises, instead of silently reading the wrong circuit.
"""
from __future__ import annotations

import cmath
import math
from collections import defaultdict
from dataclasses import dataclass, field

import opendssdirect as dss

from .config import ROOT

NETWORKS = {
    "ieee13": {
        "file": "networks/13Bus/IEEE13Nodeckt.dss",
        "source_bus": "650",
        "head_line": "650632",
        "published_taps": {"reg1": 1.0625, "reg2": 1.05, "reg3": 1.06875},
        # The stock file divides the substation transformer impedance by 1000, because the published
        # load flow holds bus 650 at 1.0 pu. A fault study needs the real one put back.
        "substation": ("transformer.sub", 1.0, 8.0),
        "line_config": {
            "mtx601": ("556.5 ACSR", 730), "mtx602": ("4/0 ACSR", 340), "mtx603": ("1/0 ACSR", 230),
            "mtx604": ("1/0 ACSR", 230), "mtx605": ("1/0 ACSR", 230), "mtx606": ("250 AA CN cable", 260),
            "mtx607": ("1/0 AA TS cable", 165),
        },
    },
    "ieee123": {
        "file": "networks/123Bus/IEEE123Master.dss",
        "source_bus": "150",
        "head_line": "l115",
        "published_taps": {"reg1a": 1.04375, "reg2a": 0.99375, "reg3a": 1.0, "reg3c": 0.99375,
                           "reg4a": 1.05, "reg4b": 1.00625, "reg4c": 1.03125},
        "substation": None,  # stock file has no substation transformer; fault mode adds the documented one
        "line_config": {
            **{str(i): ("336.4 ACSR", 530) for i in range(1, 9)},
            "9": ("1/0 ACSR", 230), "10": ("1/0 ACSR", 230), "11": ("1/0 ACSR", 230),
            "12": ("1/0 AA CN cable", 175),
        },
    },
}
# Source equivalent, ohms at 115 kV: Kersting & Shirek, "Short Circuit Analysis of IEEE Test Feeders" (2012), eq. 15.
# The Source.txt shipped in the same IEEE zip lists other values (1.5+j11.6, 4.8+j21.1). Those do not
# reproduce the published currents (about 3% low at the substation); these do.
SC_SOURCE = {"r1": 0.7673, "x1": 4.7852, "r0": 0.3474, "x0": 8.5180}
# 13-bus ties/switches need no edits. On the 123-bus feeder the stock file parks open ties on dummy buses.
TIES_123 = {"sw7": "300.1.2.3", "sw8": "94.1"}
# Two section lengths in the OpenDSS copy of the 123-bus feeder disagree with the IEEE line data
# (80-81: 475 ft, 89-90: 225 ft); see docs/VALIDATION.md.
CORRECTIONS_123 = {"l81": (0.175, 0.475), "l89": (0.250, 0.225)}
CONDUCTOR_336_PHASING = {"1": "ABC", "2": "CAB", "3": "BCA", "4": "CBA", "5": "BAC", "6": "ACB"}
PHASE = {1: "A", 2: "B", 3: "C"}


class StudyError(RuntimeError):
    """The study could not be run or did not converge. Never swallowed: no result beats a wrong one."""


@dataclass
class Snapshot:
    """One solved operating point."""
    v_pu: dict[tuple[str, int], float]
    line_amps: dict[str, list[float]]
    loading: dict[str, float]
    source_kw: float
    source_kvar: float
    loss_kw: float
    taps: dict[str, float]
    head_amps: list[float] = field(default_factory=list)
    xfmr_loading: dict[str, float] = field(default_factory=dict)

    @property
    def vmin(self):
        return min((v, *k) for k, v in self.v_pu.items())

    @property
    def vmax(self):
        return max((v, *k) for k, v in self.v_pu.items())

    @property
    def max_loading(self):
        return max(((p, n) for n, p in self.loading.items()), default=(0.0, None))


class Feeder:
    _active: "Feeder | None" = None

    def __init__(self, name: str = "ieee13", load_mult: float = 1.0, mode: str = "planning",
                 corrected: bool = True):
        """mode: planning (regulators act) | published (taps locked at IEEE values) | fault."""
        if name not in NETWORKS:
            raise ValueError(f"unknown network {name!r}; choose from {sorted(NETWORKS)}")
        if mode not in ("planning", "published", "fault"):
            raise ValueError(f"unknown mode {mode!r}")
        self.name, self.meta, self.mode = name, NETWORKS[name], mode
        self.edits: list[str] = []
        self.assumptions: list[str] = []
        Feeder._active = self
        path = ROOT / self.meta["file"]
        dss.Basic.AllowChangeDir(False)
        self.cmd("clear")
        self.cmd(f'redirect "{path}"')
        if name == "ieee123":
            for sw, bus in TIES_123.items():
                self.cmd(f"line.{sw}.bus2={bus}")
                self.cmd(f"line.{sw}.enabled=no")
            if corrected:
                for ln, (_, kft) in CORRECTIONS_123.items():
                    self.cmd(f"line.{ln}.length={kft}")
                self.assumptions.append("Line lengths L81 and L89 corrected to the IEEE line data")
            self.cmd("set voltagebases=[4.16 0.48]")
            self.cmd("calcvoltagebases")
        self._apply_ratings()
        if mode == "published":
            for t, tap in self.meta["published_taps"].items():
                self.cmd(f"transformer.{t}.wdg=2 tap={tap}")
            self.cmd("set controlmode=off")
        elif mode == "fault":
            self._fault_model()
        else:
            self.cmd("set controlmode=static")
            self.cmd("set maxcontroliter=100")
            self.cmd("set maxiterations=100")  # the default 15 is too few for very large DER on weak branches
        self.base_kw = {n: self._load_kw(n) for n in dss.Loads.AllNames()}
        self.load_mult = 1.0
        if load_mult != 1.0:
            self.scale_load(load_mult)

    # ---- low level -------------------------------------------------------------------------
    def cmd(self, text: str) -> str:
        if Feeder._active is not self:
            raise StudyError("this Feeder is no longer the active OpenDSS circuit; load it again")
        try:
            dss.Text.Command(text)
        except Exception as e:
            raise StudyError(f"OpenDSS rejected {text!r}: {e}") from e
        return dss.Text.Result()

    def edit(self, text: str) -> None:
        """A model change that should appear in the study record."""
        self.cmd(text)
        self.edits.append(text)

    def _load_kw(self, n):
        dss.Loads.Name(n)
        return dss.Loads.kW()

    def _apply_ratings(self):
        self.unrated = []
        for ln in dss.Lines.AllNames():
            dss.Lines.Name(ln)
            if dss.Lines.IsSwitch() or ln.startswith("sw"):
                continue
            cfg = self.meta["line_config"].get(dss.Lines.LineCode().lower())
            if cfg:
                self.cmd(f"line.{ln}.normamps={cfg[1]} emergamps={cfg[1]}")
            else:
                self.unrated.append(ln)

    def _fault_model(self):
        s = SC_SOURCE
        if self.name == "ieee13":
            t, r, x = self.meta["substation"]
            self.cmd(f"vsource.source.r1={s['r1']} x1={s['x1']} r0={s['r0']} x0={s['x0']} pu=1.0")
            self.cmd(f"{t}.xhl={x} %loadloss={r}")
            self.cmd("transformer.xfm1.xhl=2 %loadloss=1.1")
        else:
            self.cmd("vsource.source.bus1=hvsource basekv=115 pu=1.0 angle=30 "
                     f"r1={s['r1']} x1={s['x1']} r0={s['r0']} x0={s['x0']}")
            self.cmd("new transformer.sub phases=3 windings=2 buses=[hvsource 150] conns=[delta wye] "
                     "kvs=[115 4.16] kvas=[5000 5000] xhl=8 %loadloss=1")
            self.cmd("set voltagebases=[115 4.16 0.48]")
            self.cmd("calcvoltagebases")
        for t in self.meta["published_taps"]:
            self.cmd(f"transformer.{t}.wdg=2 tap=1.0")
        for ld in dss.Loads.AllNames():
            self.cmd(f"load.{ld}.enabled=no")
        for c in dss.Capacitors.AllNames():
            self.cmd(f"capacitor.{c}.enabled=no")
        self.cmd("set controlmode=off")

    # ---- operating point --------------------------------------------------------------------
    def scale_load(self, mult: float):
        """Uniform load growth. Set on the loads themselves so generators are not scaled too."""
        if not 0 < mult < 5:
            raise ValueError(f"load multiplier {mult} is outside the sensible range (0, 5)")
        for n, kw in self.base_kw.items():
            dss.Loads.Name(n)
            pf = dss.Loads.PF()
            dss.Loads.kW(kw * mult)
            dss.Loads.PF(pf)
        self.load_mult = mult

    def freeze_controls(self):
        self.cmd("set controlmode=off")

    def release_controls(self):
        self.cmd("set controlmode=static")

    def solve(self) -> Snapshot:
        self.cmd("solve")
        if not dss.Solution.Converged():
            raise StudyError(f"load flow did not converge on {self.name} at load x{self.load_mult:.2f}")
        return self._snapshot()

    def _snapshot(self) -> Snapshot:
        v = {}
        names = dss.Circuit.AllNodeNames()
        for node, pu in zip(names, dss.Circuit.AllBusMagPu()):
            bus, ph = node.rsplit(".", 1)
            if pu > 0.05 and bus not in ("sourcebus", "hvsource"):
                v[(bus, int(ph))] = float(pu)
        amps, loading, head = {}, {}, []
        for ln in dss.Lines.AllNames():
            dss.Circuit.SetActiveElement(f"line.{ln}")
            if not dss.CktElement.Enabled():
                continue
            n = dss.CktElement.NumPhases()
            i = [float(x) for x in dss.CktElement.CurrentsMagAng()[0:2 * n:2]]
            amps[ln] = i
            rating = dss.CktElement.NormalAmps()
            if ln not in self.unrated and not ln.startswith("sw") and ln != "671692":
                loading[ln] = 100 * max(i) / rating
            if ln == self.meta["head_line"]:
                head = i
        xf = {}
        for t in dss.Transformers.AllNames():
            dss.Transformers.Name(t)
            dss.Transformers.Wdg(1)
            n = dss.CktElement.NumPhases()
            rated = dss.Transformers.kVA() / (dss.Transformers.kV() * (math.sqrt(3) if n == 3 else 1))
            xf[t] = 100 * max(float(x) for x in dss.CktElement.CurrentsMagAng()[0:2 * n:2]) / rated
        p = dss.Circuit.TotalPower()
        return Snapshot(v, amps, loading, -float(p[0]), -float(p[1]), float(dss.Circuit.Losses()[0]) / 1000,
                        self.taps(), head, xf)

    def taps(self) -> dict[str, float]:
        out = {}
        for t in self.meta["published_taps"]:
            dss.Transformers.Name(t)
            dss.Transformers.Wdg(2)
            out[t] = float(dss.Transformers.Tap())
        return out

    def voltage(self, bus: str) -> dict[int, complex]:
        dss.Circuit.SetActiveBus(bus)
        ma = dss.Bus.puVmagAngle()
        return {ph: cmath.rect(ma[2 * k], math.radians(ma[2 * k + 1])) for k, ph in enumerate(dss.Bus.Nodes())}

    def sequence(self, bus: str) -> tuple[complex, complex] | None:
        """Positive and negative sequence voltage, pu."""
        v = self.voltage(bus)
        if not {1, 2, 3} <= set(v):
            return None
        a = cmath.rect(1, 2 * math.pi / 3)
        return (v[1] + a * v[2] + a * a * v[3]) / 3, (v[1] + a * a * v[2] + a * v[3]) / 3

    def unbalance_pct(self, bus: str) -> float | None:
        """Negative over positive sequence voltage."""
        s = self.sequence(bus)
        return None if s is None else 100 * abs(s[1]) / abs(s[0])

    def reconductor(self, line: str):
        """Rebuild a section with 556.5 ACSR on the same poles (IEEE configuration 601: spacing 500, 4/0 neutral)."""
        dss.Lines.Name(line)
        old = dss.Lines.LineCode().lower()
        if old == "mtx602":
            phasing = "CAB"
        elif old in CONDUCTOR_336_PHASING:
            phasing = CONDUCTOR_336_PHASING[old]
        else:
            raise ValueError(f"no 556.5 ACSR rebuild defined for line {line} (line code {old})")
        kft = dss.Lines.Length() * (0.001 if self.name == "ieee13" else 1.0)
        # IEEE 601 in ohm/mile, listed A,B,C for pole positions B,A,C
        r = {"AA": .3465, "AB": .1560, "AC": .1580, "BB": .3375, "BC": .1535, "CC": .3414}
        x = {"AA": 1.0179, "AB": .5017, "AC": .4236, "BB": 1.0478, "BC": .3849, "CC": 1.0348}
        pos_to_601 = dict(zip(phasing, "BAC"))
        def low_tri(z):
            rows = []
            for i, a in enumerate("ABC"):
                rows.append(" ".join(f"{z[''.join(sorted(pos_to_601[a] + pos_to_601[b]))] / 5.28:.6f}" for b in "ABC"[: i + 1]))
            return "[" + " | ".join(rows) + "]"
        self.edit(f"line.{line}.rmatrix={low_tri(r)} xmatrix={low_tri(x)} cmatrix=[2.85 | -0.92 3.00 | -0.35 -0.58 2.71] "
                  f"units=kft length={kft:.4f} normamps=730 emergamps=730")

    def upgrade_transformer(self, name: str, kva: float):
        """Replace a transformer with a larger one. ASSUMPTION: same percent impedance."""
        self.edit(f"transformer.{name}.kvas=[{kva} {kva}]")

    # ---- topology ---------------------------------------------------------------------------
    def bus_phases(self) -> dict[str, tuple[int, ...]]:
        out = defaultdict(set)
        for n in dss.Circuit.AllNodeNames():
            b, p = n.rsplit(".", 1)
            out[b].add(int(p))
        return {b: tuple(sorted(p)) for b, p in out.items()}

    def branches(self, include_open: bool = False) -> list[dict]:
        """Lines and two-winding transformers as graph edges."""
        out = []
        for cls, names in (("line", dss.Lines.AllNames()), ("transformer", dss.Transformers.AllNames())):
            for n in names:
                dss.Circuit.SetActiveElement(f"{cls}.{n}")
                on = bool(dss.CktElement.Enabled())
                if not on and not include_open:
                    continue
                b = [x.split(".")[0].lower() for x in dss.CktElement.BusNames()[:2]]
                nodes = [int(x) for x in dss.CktElement.NodeOrder()[: dss.CktElement.NumPhases()] if x]
                out.append({"id": f"{cls}.{n}", "from": b[0], "to": b[1], "closed": on, "phases": tuple(sorted(nodes))})
        return out

    def loads(self) -> list[dict]:
        out = []
        for n in dss.Loads.AllNames():
            dss.Loads.Name(n)
            dss.Circuit.SetActiveElement(f"load.{n}")
            bus = dss.CktElement.BusNames()[0].lower().split(".")
            out.append({"id": n, "bus": bus[0], "phases": tuple(int(x) for x in bus[1:] if x != "0") or (1, 2, 3),
                        "kw": self.base_kw[n] * self.load_mult, "enabled": bool(dss.CktElement.Enabled()),
                        "kv": dss.Loads.kV(), "delta": bool(dss.Loads.IsDelta()), "pf": dss.Loads.PF()})
        return out

    def base_kv_ln(self, bus: str) -> float:
        dss.Circuit.SetActiveBus(bus)
        return dss.Bus.kVBase()

    def add_der(self, name: str, bus: str, kw: float, pf: float = 1.0, phases: tuple[int, ...] = (1, 2, 3)):
        """Constant-power DER. Positive kW exports."""
        kv = self.base_kv_ln(bus) * (math.sqrt(3) if len(phases) > 1 else 1)
        nodes = ".".join(map(str, phases))
        self.edit(f"new generator.{name} phases={len(phases)} bus1={bus}.{nodes} kv={kv:.4f} kw={kw:.3f} "
                  f"pf={pf} model=1 vminpu=0.7 vmaxpu=1.3")
