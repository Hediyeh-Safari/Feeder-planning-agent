# DRAFT connection impact assessment, DEMO-003

> Made-up application on a public IEEE test feeder. A draft for an engineer to review, not a decision.

**Can connect.** No limit is broken at 25 kW.

## 1. The request

| | |
|---|---|
| Applicant | Example Farm Rooftop (made up) |
| Connection point | bus 85, phase C, IEEE 123-bus feeder, 4.16 kV |
| Size | 25 kW solar, 1 unit |
| Size class | small, simplified assessment |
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
| 2027-02-24 | Simplified assessment due, 30 days after a complete application | DERCP Appendix E |
| 2027-08-24 | Connection cost agreement due, 6 months after the CIA | DERCP 6.1 |

## 4. Checks at 25 kW

Solved in OpenDSS at peak load and at 32% of peak, the light load that step 4 found in real Ontario data for this kind of DER.

| Check | Result | Limit | Status | Rule from |
|---|---|---|---|---|
| Voltage at the connection point | 1.033 to 1.037 pu | 0.94 to 1.06 pu | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.1 ii |
| Voltage not lower than before | +0.4% | 0% or higher | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.1 ii |
| Voltage change when the largest unit connects | 0.4%. Worst at peak load | 4% | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.3 ii |
| Voltage change if the whole site trips | 0.4%. Worst at peak load | 4% | **Met** | This project's own assumption |
| Voltage unbalance from the DER alone | 0.1%. Worst at bus 83, light load | 2% | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.2 vi |
| Line and transformer loading | 119%. l115 was already over its rating at peak. The DER does not make it worse | 100% | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 v |
| Power factor | 1.00 | 0.90 to 1.00 | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.2.2.6 ii |
| Fault current | 1.3 kA. The DER adds up to 15 A to 1,323 A at its bus | 12.5 kA | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 iv, v |
| Relays and reclosers still work | 1.1% of fault current. Single-phase site: share of the fault current only | small | **Met** | This project's own assumption |
| Reverse flow at the substation | 1,108 kW | 0 kW or higher | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.4 vi |
| Transfer trip | 2% of light load | 1 MW, or 50% from 250 kW | **Met** | [Hydro One, transfer trip update to the OEB DER Connections working group](https://www.oeb.ca/sites/default/files/DER-Connections-WG-Tranch4-Meeting1-20220822-2.4-HONI-TT-Update.pdf), slide 2 |
| Power quality monitoring | 25 kW | 250 kW | **Met** | [Hydro One DER Technical Interconnection Requirements at Voltages 50 kV and Below, DP-12-001 R0](https://www.hydroone.com/businessservices_/generators_/Documents/Distributed%20Generation%20Technical%20Interconnection%20Requirements.pdf), s. 2.1.19 |

## For the engineer to decide

- [ ] If the drawing and the protection philosophy are acceptable
- [ ] Grounding and temporary overvoltage, TIR 2.1.10 and 2.1.11, which are not studied here
- [ ] Transfer trip, after talking to the transmitter
- [ ] The final capacity, conditions and cost, and the signature

Reviewed by: ____________________  P.Eng. no.: __________  Date: __________
