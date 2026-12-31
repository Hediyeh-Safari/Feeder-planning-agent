# DRAFT connection impact assessment, DEMO-001

> Made-up application on a public IEEE test feeder. A draft for an engineer to review, not a decision.

**Change needed.** Not acceptable at 2,500 kW. 2 of 11 checks are not met. Up to 1,760 kW passes, with 3 conditions. The full size also passes if it absorbs reactive power at 0.95 power factor.

## 1. The request

| | |
|---|---|
| Applicant | Example Solar Farm (made up) |
| Connection point | bus 83, phase ABC, IEEE 123-bus feeder, 4.16 kV |
| Size | 2,500 kW solar, 2 units |
| Size class | mid-sized |
| Studied by | distributor, transmitter |

## 2. Is the application complete?

| Item | Received | Rule from |
|---|---|---|
| Application form | yes | [OEB Distributed Energy Resources Connection Procedures, version 3](https://www.rds.oeb.ca/CMWebDrawer/Record/926217/File/document), s. 5.5 |
| Single line diagram | yes | [OEB Distributed Energy Resources Connection Procedures, version 3](https://www.rds.oeb.ca/CMWebDrawer/Record/926217/File/document), s. 5.5 |
| Engineer's stamp on the drawing | yes | [OEB Distributed Energy Resources Connection Procedures, version 3](https://www.rds.oeb.ca/CMWebDrawer/Record/926217/File/document), Appendix B |
| Protection philosophy | yes | [OEB Distributed Energy Resources Connection Procedures, version 3](https://www.rds.oeb.ca/CMWebDrawer/Record/926217/File/document), s. 5.5 |
| Payment for the study | yes | [OEB Distributed Energy Resources Connection Procedures, version 3](https://www.rds.oeb.ca/CMWebDrawer/Record/926217/File/document), s. 5.5 |
| Transformer data | yes | [OEB Distributed Energy Resources Connection Procedures, version 3](https://www.rds.oeb.ca/CMWebDrawer/Record/926217/File/document), Appendix B |
| Generator or inverter data | yes | [OEB Distributed Energy Resources Connection Procedures, version 3](https://www.rds.oeb.ca/CMWebDrawer/Record/926217/File/document), Appendix B |

## 3. Dates

| Date | Step | Rule from |
|---|---|---|
| 2027-01-11 | Application received |  |
| 2027-01-25 | Completeness review due | DERCP 5.5 |
| 2027-04-10 | CIA due, 75 days after a complete application | DERCP 5.6 |
| 2027-10-10 | Connection cost agreement due, 6 months after the CIA | DERCP 6.1 |

## 4. Checks at 2,500 kW

Solved in OpenDSS at peak load and at 32% of peak, the light load that step 4 found in real Ontario data for this kind of DER.

| Check | Result | Limit | Status | Rule from |
|---|---|---|---|---|
| Voltage at the connection point | 1.054 to 1.065 pu. Highest voltage on the feeder: 1.065 pu at bus 83, light load | 0.94 to 1.06 pu | **Not met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.1 ii |
| Voltage not lower than before | +4.3% | 0% or higher | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.1 ii |
| Voltage change when the largest unit connects | 2.5%. Worst at peak load | 4% | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.3 ii |
| Voltage change if the whole site trips | 4.8%. Worst at peak load | 4% | **Not met** | This project's own assumption |
| Line and transformer loading | 64%. Highest: l81, light load | 100% | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 v |
| Power factor | 1.00 | 0.90 to 1.00 | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.6 ii |
| Fault current | 8.9 kA. The DER adds up to 486 A to 2,354 A at its bus | 12.5 kA | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 iv, v |
| Relays and reclosers still work | 6.8% less current seen | 10% less | **Met** | This project's own assumption |
| Reverse flow at the substation | -1,291 kW. Regulators, meters and the station must accept flow in both directions | 0 kW or higher | **Condition** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 vi |
| Transfer trip | 224% of light load. Plan for transfer trip. Hydro One decides during its own study | 1 MW, or 50% from 250 kW | **Condition** | [Hydro One, transfer trip update to the OEB DER Connections working group](https://www.oeb.ca/sites/default/files/DER-Connections-WG-Tranch4-Meeting1-20220822-2.4-HONI-TT-Update.pdf), slide 2 |
| Power quality monitoring | 2,500 kW. Install power quality monitoring | 250 kW | **Condition** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.19 |

## 5. What would work?

| Option | Checks not met | Left to an engineer |
|---|---|---|
| Same size, absorbing reactive power at 0.95 power factor | none | none |
| Same size, absorbing reactive power at 0.90 power factor | none | Voltage not lower than before |
| Smaller site, 1,760 kW | none | none |

### Checks at 1,760 kW

| Check | Result | Limit | Status | Rule from |
|---|---|---|---|---|
| Voltage at the connection point | 1.053 to 1.060 pu | 0.94 to 1.06 pu | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.1 ii |
| Voltage not lower than before | +3.2% | 0% or higher | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.1 ii |
| Voltage change when the largest unit connects | 1.8%. Worst at peak load | 4% | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.3 ii |
| Voltage change if the whole site trips | 3.5%. Worst at peak load | 4% | **Met** | This project's own assumption |
| Line and transformer loading | 76%. Highest: l115, peak load | 100% | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 v |
| Power factor | 1.00 | 0.90 to 1.00 | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.6 ii |
| Fault current | 8.8 kA. The DER adds up to 342 A to 2,354 A at its bus | 12.5 kA | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 iv, v |
| Relays and reclosers still work | 4.9% less current seen | 10% less | **Met** | This project's own assumption |
| Reverse flow at the substation | -595 kW. Regulators, meters and the station must accept flow in both directions | 0 kW or higher | **Condition** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 vi |
| Transfer trip | 158% of light load. Plan for transfer trip. Hydro One decides during its own study | 1 MW, or 50% from 250 kW | **Condition** | [Hydro One, transfer trip update to the OEB DER Connections working group](https://www.oeb.ca/sites/default/files/DER-Connections-WG-Tranch4-Meeting1-20220822-2.4-HONI-TT-Update.pdf), slide 2 |
| Power quality monitoring | 1,760 kW. Install power quality monitoring | 250 kW | **Condition** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.19 |

## Conditions

- Reverse flow at the substation: Regulators, meters and the station must accept flow in both directions
- Transfer trip: Plan for transfer trip. Hydro One decides during its own study
- Power quality monitoring: Install power quality monitoring

## For the engineer to decide

- [ ] If the drawing and the protection philosophy are acceptable
- [ ] Grounding and temporary overvoltage, TIR 2.1.10 and 2.1.11, which are not studied here
- [ ] Transfer trip, after talking to the transmitter
- [ ] The final capacity, conditions and cost, and the signature

Reviewed by: ____________________  P.Eng. no.: __________  Date: __________
