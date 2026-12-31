# Enterprise WAN Network & Python Reliability Validation

**Evans Adomah Fordjour | Network Engineering & Automation Portfolio**

A Cisco Packet Tracer lab that models a headquarters and a regional branch connected through two independent simulated internet service provider (ISP) paths. The project demonstrates dynamic routing, WAN redundancy, network segmentation, secure administration, VPN configuration and reproducible Python-assisted reliability testing.

![Enterprise WAN topology — HQ, branch, dual ISP links and validation workflow](topology.png)

## Project objectives

- Build a dual-path enterprise WAN with automatic route selection and a backup carrier circuit.
- Separate business, support and management traffic using VLANs, router-on-a-stick and access control lists.
- Configure site-to-site IPsec protection across both simulated WAN paths.
- Measure network behaviour during controlled failures, using timestamped observations and automated Python reporting.
- Document design decisions, troubleshooting actions and evidence that another engineer can reproduce.

## Technologies and skills

| Area | Technologies demonstrated |
|---|---|
| Routing and redundancy | OSPF area 0, interface cost, primary/backup routing, failback |
| Switching | Cisco Catalyst 2960, IEEE 802.1Q trunks, VLANs, port security, PortFast, BPDU Guard |
| Network services | Router-based DHCP pools, IPv4 address planning, DHCP exclusions |
| Security | Extended ACLs, management-source ACLs, SSH, policy-based site-to-site IPsec configuration |
| Automation | Python 3, timestamped event logging, CSV/JSONL, HTML reporting, unit testing |
| Operations | Fault isolation, route verification, incident documentation and recovery testing |

## Network design

| Site | VLAN 10 | VLAN 20 | VLAN 99 |
|---|---|---|---|
| HQ | 10.20.10.0/24 — administration | 10.20.20.0/24 — application/test endpoint | 10.20.99.0/24 — management |
| Branch | 10.30.10.0/24 — users | 10.30.20.0/24 — support | 10.30.99.0/24 — management |

Site gateway addresses end in `.1`. The four client DHCP pools reserve `.1–.99` and `.200–.254`, allowing dynamic assignments in the range `.100–.199`.

The Cisco 2911 WAN routers use two routed links and separate crypto maps. OSPF cost 10 on the ISP-A path and cost 100 on the ISP-B path establishes the intended routing preference.

| Path | HQ WAN interface | Branch WAN interface | Expected HQ next hop | Expected branch next hop |
|---|---|---|---|---|
| ISP-A — preferred | Gi0/1, 172.16.1.1/30 | Gi0/1, 172.16.1.6/30 | 172.16.1.2 | 172.16.1.5 |
| ISP-B — backup | Gi0/2, 172.16.2.1/30 | Gi0/2, 172.16.2.6/30 | 172.16.2.2 | 172.16.2.5 |

The two ISP devices participate in a private simulated OSPF underlay. This is not a production Internet/SD-WAN deployment. A single site-router or access-switch failure remains outside the scope of this path-resilience design.

## Network reliability testing

The four controlled reliability scenarios are:

| ID | Scenario | Expected routing behaviour |
|---|---|---|
| WAN-01 | Remote primary ISP-A link failure | Traffic reroutes through ISP-B |
| WAN-02 | Branch primary uplink failure | Traffic reroutes through ISP-B |
| WAN-03 | Backup ISP-B failure while ISP-A is healthy | Traffic continues through ISP-A |
| WAN-04 | Primary ISP-A restoration | OSPF prefers ISP-A again |

A baseline ping is performed from BR-USER to the actual HQ-APP address in VLAN20 before each trial. The operator records observed timeouts, successful responses and expected route confirmation. The Python tool calculates detection delay, recovery time, observed downtime and route confirmation delay, then generates reports. VPN security associations and encrypted packet counters are assessed separately; successful connectivity alone does not prove encryption.

**Evidence and status:** the [configuration validation report](validation_report.md) distinguishes inspected configuration, known review items, software tests and live experiments. The [test plan](validation_test_plan.md) describes the reproducible experiment procedure. Actual failover durations and live VPN verification are not claimed until captured from Packet Tracer.

## Run the Python validation tool

Requirements: Python 3.9 or later, Cisco Packet Tracer, and the project topology. No third-party Python libraries are required.

1. Download [Enterprise-WAN.pkt](Enterprise-WAN.pkt) and open it with compatible Cisco Packet Tracer software.
2. Save a baseline copy of the lab and confirm connectivity.
3. Clone or download this repository and open a terminal in the project folder.
4. Run the Python script:

```bash
python network_reliability.py
```

For Windows, `py network_reliability.py` is an alternative.

Choose a test scenario, enter the actual HQ-APP IPv4 address, confirm the baseline, inject the displayed interface fault in Packet Tracer, and enter the observed events. The tool supports operator wall-clock timing and simulator event time; these are reported separately.

```text
d = observed timeout
u = successful reply
p = expected route confirmed
m = route mismatch
e = end trial and generate report
x = abort trial
```

After completing a trial, the script produces the `results/` directory with:

- `events.csv` — timestamped event-level evidence.
- `trial_results.csv` — trial outcomes and measured timings.
- `trials.jsonl` — stored trial records.
- `validation_report.html` — browser-readable visual report.
- `evidence/` — screenshots and CLI output supplied by the operator.

To regenerate reports or run the calculation tests:

```bash
python network_reliability.py --report
python -m unittest -v test_network_reliability.py
```

The delivered software test suite contains eight tests and passed at build time. These test the Python program's calculations and reporting, **not** the live network's recovery speed.

The tool is operator-assisted because Packet Tracer devices are simulated; it does not log in to the routers over external SSH or automatically inject a fault. A future GNS3 or physical-device version could automate this step using ICMP and SSH.

## Troubleshooting and engineering decisions

The lab was developed through iterative troubleshooting rather than configuration alone. Among the faults identified and corrected were a physically connected access port that was not the configured trunk, missing headquarters DHCP pools, incorrect management ACL source and missing OSPF backup cost. The final inspected snapshot still showed two review items: the headquarters switch management SVI and the placement of the optional DNS/application server. These are documented with corrective actions in the validation report rather than represented as successful live service tests.

The lab uses a legacy Packet Tracer-compatible IKEv1/IPsec policy for learning; a production implementation would require current approved cryptography, IKEv2, proper carrier isolation and resilient network services.

## Repository files

| File | Purpose |
|---|---|
| [Enterprise-WAN.pkt](Enterprise-WAN.pkt) | Cisco Packet Tracer topology and device configurations |
| [topology.png](topology.png) | Architecture diagram based on the latest supplied lab snapshot |
| [network_reliability.py](network_reliability.py) | Interactive event logger and report generator |
| [test_network_reliability.py](test_network_reliability.py) | Automated Python tests |
| [validation_report.md](validation_report.md) | Configuration audit, evidence status and review items |
| [validation_test_plan.md](validation_test_plan.md) | Live tests, expected results and evidence requirements |

## Author

**Evans Adomah Fordjour**  
MSc Network Management and Cloud Computing  
CCNA | CCNP Enterprise | Azure Administrator  
Network engineering, infrastructure, resilience and Python-based automation
