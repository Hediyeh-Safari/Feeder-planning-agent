---
name: forecast
description: Forecast tomorrow's load and solar, estimate minimum load or a one-in-ten peak, or count the hours a year a feeder limit is reached.
---
1. Install the extra packages once: `pip install -e ".[forecast]"`. The first run downloads public data from IESO and NASA POWER.
2. Run `fpa forecast` for the numbers, or `fpa report --study forecast` for the report and page. It takes about 5 minutes.
3. Report the forecast error next to the error of the simple guess (`same hour yesterday`). Never give one without the other.
4. For DER screening, take `minimum_load` from here instead of the 35% default: `fpa hosting --min-load-mult <any_hour>`.

- `model` uses the weather that really happened. Say that its error is a best case.
- The forecast is low in heat waves. For overload warnings use the P90 row.
- PV output is modelled from satellite data. It is not a meter reading.
- The load is real, but it belongs to one postal area, scaled to an IEEE feeder. Do not present it as a utility feeder.
- All times are Eastern Standard Time, with no daylight saving.
