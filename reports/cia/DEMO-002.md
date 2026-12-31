# DRAFT connection impact assessment, DEMO-002

> Made-up application on a public IEEE test feeder. A draft for an engineer to review, not a decision.

**Can connect with conditions.** No limit is broken at 500 kW. 3 conditions to meet.

## 1. The request

| | |
|---|---|
| Applicant | Example Battery Site (made up) |
| Connection point | bus 675, phase ABC, IEEE 13-bus feeder, 4.16 kV |
| Size | 500 kW storage, 2 units |
| Size class | small |
| Studied by | distributor |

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
| 2027-03-26 | CIA due, 60 days after a complete application | DERCP 5.6 |
| 2027-09-26 | Connection cost agreement due, 6 months after the CIA | DERCP 6.1 |

## 4. Checks at 500 kW

Solved in OpenDSS at peak load and at 22% of peak, the light load that step 4 found in real Ontario data for this kind of DER.

| Check | Result | Limit | Status | Rule from |
|---|---|---|---|---|
| Voltage at the connection point | 0.971 to 1.045 pu | 0.94 to 1.06 pu | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.1 ii |
| Voltage not lower than before | +0.3% | 0% or higher | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.1 ii |
| Voltage change when the largest unit connects | 0.5%. Worst at peak load | 4% | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.3 ii |
| Voltage change if the whole site trips | 0.9%. Worst at peak load | 4% | **Met** | This project's own assumption |
| Line and transformer loading | 118%. xfm1 was already over its rating at peak. The DER does not make it worse | 100% | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 v |
| If the battery charges at peak | 0.960 pu lowest. Do not charge at peak: 692675 would be loaded to 107% | 0.94 pu, and no new overload | **Condition** | This project's own assumption |
| Power factor | 1.00 | 0.90 to 1.00 | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.6 ii |
| Fault current | 4.9 kA. The DER adds up to 97 A to 3,121 A at its bus | 12.5 kA | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 iv, v |
| Relays and reclosers still work | 0.1% less current seen | 10% less | **Met** | This project's own assumption |
| Reverse flow at the substation | 271 kW | 0 kW or higher | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 vi |
| Transfer trip | 66% of light load. Plan for transfer trip. Hydro One decides during its own study | 1 MW, or 50% from 250 kW | **Condition** | [Hydro One, transfer trip update to the OEB DER Connections working group](https://www.oeb.ca/sites/default/files/DER-Connections-WG-Tranch4-Meeting1-20220822-2.4-HONI-TT-Update.pdf), slide 2 |
| Power quality monitoring | 500 kW. Install power quality monitoring | 250 kW | **Condition** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.19 |

## Conditions

- If the battery charges at peak: Do not charge at peak: 692675 would be loaded to 107%
- Transfer trip: Plan for transfer trip. Hydro One decides during its own study
- Power quality monitoring: Install power quality monitoring

## For the engineer to decide

- [ ] If the drawing and the protection philosophy are acceptable
- [ ] Grounding and temporary overvoltage, TIR 2.1.10 and 2.1.11, which are not studied here
- [ ] Transfer trip, after talking to the transmitter
- [ ] The final capacity, conditions and cost, and the signature

Reviewed by: ____________________  P.Eng. no.: __________  Date: __________
