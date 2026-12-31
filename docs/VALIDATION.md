# Validation

Published values come from the IEEE PES test feeder documents (`feeder13.zip`, `feeder123.zip`, <https://cmte.ieee.org/pes-testfeeders/resources/>) and are stored in `data/published/`. Run `fpa validate --network ieee13` or `ieee123` to repeat this.

| | 13-bus | 123-bus |
|---|---|---|
| Node voltages compared | 35 | 268 |
| Largest difference | 0.0013 pu | 0.0005 pu |
| Source power, published / OpenDSS | 3577.2 / 3578.0 kW | 3620.5 / 3622.0 kW |
| Losses, published / OpenDSS | 111.1 / 110.5 kW | 95.6 / 95.7 kW |

Regulator taps are locked at the published positions for this comparison. In planning studies the regulators move on their own.

## Two line lengths that differ from IEEE

The OpenDSS copy of the 123-bus feeder used here (from the dss-extensions mirror) has two section lengths that disagree with the IEEE line data:

| Section | OpenDSS file | IEEE line data |
|---|---|---|
| L81, bus 80 to 81 | 175 ft | 475 ft |
| L89, bus 89 to 90 | 250 ft | 225 ft |

The distances printed in the published voltage profile support the IEEE values: 0.914 to 1.004 miles is 475 ft. With the IEEE lengths the largest voltage difference falls from 0.0014 to 0.0005 pu. The original files in `networks/` are unchanged; the correction is applied in `engine.py` and listed in every study that uses it.

## Not compared

- **Bus 610 (123-bus):** it is on a delta secondary with no ground reference, so its line-to-neutral voltage is not a meaningful quantity.
- **XFXFM1 and XF1:** internal transformer nodes in the published listing with no matching bus in the OpenDSS model.

## Fault currents

Published values come from the IEEE short-circuit test case and are stored in `data/published/*_faults.csv`. Run `fpa validate-faults --network ieee13` or `ieee123` to repeat this.

| | 13-bus | 123-bus |
|---|---|---|
| Bolted fault currents compared | 209 | 1,508 |
| Largest difference | 0.23% | 1.52% |
| Average difference | 0.09% | 0.46% |

- **Source impedance:** the values in Kersting and Shirek, "Short Circuit Analysis of IEEE Test Feeders" (2012), eq. 15, reproduce the published currents. The values in `Source.txt`, from the same IEEE download, give currents about 3% low at the substation.
- **Largest differences:** they are on the 123-bus feeder, beyond the switches. The OpenDSS model gives each closed switch a small resistance, which may explain part of it.
- **Not compared:** bus 610, on a delta secondary, and the internal transformer nodes XFXFM1 and XF1.

## Operating times

`tests/test_step2.py` replays faults in OpenDSS dynamic mode with OpenDSS `Relay` and `Fuse` objects. The times agree with this repo within 5 ms.
