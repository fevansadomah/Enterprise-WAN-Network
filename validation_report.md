# Enterprise WAN — Configuration Validation Report

**Portfolio owner:** Evans Adomah Fordjour  
**Project:** Enterprise WAN Network & Python Reliability Validation  
**Scope:** Latest supplied Packet Tracer snapshot and delivered Python tool  
**Report type:** Offline configuration audit and runtime validation readiness

## Executive summary

The inspected network contains a headquarters and a regional branch, two independent WAN paths, four routers, two access switches, four PC test endpoints and an optional server. The saved configuration demonstrates OSPF cost-based path preference, client VLAN segmentation, both-site DHCP pools, branch filtering and separate IPsec crypto maps. The Python tool is prepared to record fault/recovery observations and generate reproducible evidence.

**This is not a completed live performance test.** The Packet Tracer configuration was inspected offline. The Python calculations were tested; actual routing convergence, service availability, encrypted traffic and fault recovery measurements require operation of the simulator and capture of real results.

## Configuration audit

The following statuses refer to inspection of saved configuration, not operational pass/fail results.

| ID | Configuration item | Inspection result | Evidence / interpretation |
|---|---|---|---|
| CFG-01 | Four WAN connections | Verified | ISP-A Gi0/0 ↔ HQ-WAN Gi0/1; ISP-A Gi0/1 ↔ BR-WAN Gi0/1; ISP-B Gi0/0 ↔ HQ-WAN Gi0/2; ISP-B Gi0/1 ↔ BR-WAN Gi0/2 |
| CFG-02 | LAN uplink cabling | Verified | HQ-WAN Gi0/0 ↔ HQ-SW Gi0/1; BR-WAN Gi0/0 ↔ BR-SW Gi0/1; VLAN 10, 20 and 99 allowed |
| CFG-03 | Router-on-a-stick | Verified | Both routers have correctly addressed VLAN 10, 20, 99 subinterfaces; native VLAN 999 configured |
| CFG-04 | DHCP | Verified | Four pools configured: two HQ and two branch; client address range .100–.199 in each relevant /24 |
| CFG-05 | OSPF path preference | Verified | Primary WAN interface cost 10; backup WAN interface cost 100 on the site routers and corresponding provider interfaces; OSPF area 0 |
| CFG-06 | Network segmentation | Verified | BR-USER-IN applied inbound to branch VLAN 10; DHCP permitted, access to selected management/admin subnets denied |
| CFG-07 | IPsec configuration | Verified as configuration | Mirrored ACL 110 and two per-interface crypto maps at each WAN endpoint. Security association and encrypted traffic counters not yet independently verified |
| CFG-08 | Branch management SVI | Verified as configuration | BR-SW Vlan99 = 10.30.99.2/24; gateway 10.30.99.1 |
| CFG-09 | Headquarters management SVI | Needs review | HQ-SW management address 10.20.99.2/24 was found on Vlan999 rather than intended Vlan99 |
| CFG-10 | Optional DNS/application server | Needs review | Server0 is connected to BR-SW Gi0/2 (access VLAN999), with a configured HQ VLAN20 address 10.20.20.10/24. Placement and service connectivity are not validated |

**Audit scope:** "Verified" means the relevant saved addresses, configuration statements or cable endpoints are present. It does not establish that a protocol adjacency has converged or that a service is reachable.

## Configuration evidence: WAN paths

| Link | Subnet | Device A | Device B |
|---|---|---|---|
| Primary HQ–ISP-A | 172.16.1.0/30 | HQ-WAN Gi0/1 = 172.16.1.1 | ISP-A Gi0/0 = 172.16.1.2 |
| Primary ISP-A–BR | 172.16.1.4/30 | ISP-A Gi0/1 = 172.16.1.5 | BR-WAN Gi0/1 = 172.16.1.6 |
| Backup HQ–ISP-B | 172.16.2.0/30 | HQ-WAN Gi0/2 = 172.16.2.1 | ISP-B Gi0/0 = 172.16.2.2 |
| Backup ISP-B–BR | 172.16.2.4/30 | ISP-B Gi0/1 = 172.16.2.5 | BR-WAN Gi0/2 = 172.16.2.6 |

## Troubleshooting findings and recommended corrective actions

### Headquarters switch management

In the latest inspected snapshot, management addressing is on Vlan999. Move the management IP address to the intended management SVI on **HQ-SW**, not HQ-WAN:

```cisco
configure terminal
interface vlan 999
no ip address
shutdown
exit
interface vlan 99
ip address 10.20.99.2 255.255.255.0
no shutdown
exit
ip default-gateway 10.20.99.1
end
write memory
```

Confirm VLAN 99 exists and is carried on the LAN trunk. Test from HQ-ADMIN and verify management access under the configured ACL.

### Optional server placement

The optional server is physically attached to the branch switch while using an HQ subnet address. If its purpose is the HQ application and DNS service, move the cable from BR-SW Gi0/2 to an unused HQ switch port such as Fa0/5, configure that port for VLAN20, then retain 10.20.20.10/24 with gateway 10.20.20.1.

```cisco
HQ-SW# configure terminal
HQ-SW(config)# interface FastEthernet0/5
HQ-SW(config-if)# description HQ_APP_DNS_SERVER
HQ-SW(config-if)# switchport mode access
HQ-SW(config-if)# switchport access vlan 20
HQ-SW(config-if)# spanning-tree portfast
HQ-SW(config-if)# spanning-tree bpduguard enable
HQ-SW(config-if)# no shutdown
HQ-SW(config-if)# end
HQ-SW# write memory
```

Check server interface selection, static addressing and HTTP/DNS service configuration. The existing HQ-APP device is a PC, which remains a valid ICMP destination in VLAN20. Do not claim DNS or HTTP availability solely from a successful PC ping.

If the topology has been changed since the reviewed snapshot, repeat the inspection and update this report to match.

## Python software validation

When the supplied Python implementation was built, its eight automated tests completed successfully.

| Software test | Build-time outcome |
|---|---|
| Recovery, observed outage and detection calculations | Passed |
| No observed loss (no invented zero recovery) | Passed |
| Unrecovered and second-outage status | Passed |
| Missing route evidence handling | Passed |
| Route mismatch handling | Passed |
| Blocked / aborted trial handling | Passed |
| Report generation and separate clock modes | Passed |
| End-to-end command-line trial workflow | Passed |

Reproduce:

```bash
python -m unittest -v test_network_reliability.py
```

These are software tests using synthetic inputs in temporary directories. Their success does not represent network performance or a successful live IPsec tunnel.

## Runtime validation results

No measured trial logs or live verification screenshots were supplied when this report was prepared. Obtain actual observations using the Python tool. Do not fill in illustrative timing values as results.

| Scenario | Actual result | Fault-to-recovery | Observed outage | Route confirmation | IPsec verified |
|---|---|---:|---:|---:|---|
| WAN-01: Remote primary ISP failure | Pending | — | — | — | Not tested |
| WAN-02: Branch primary uplink failure | Pending | — | — | — | Not tested |
| WAN-03: Backup ISP failure | Pending | — | — | — | Not tested |
| WAN-04: Primary ISP restoration | Pending | — | — | — | Not tested |

Follow the [validation test plan](validation_test_plan.md). Upload the actual generated `results/validation_report.html`, `results/trial_results.csv` and selected evidence after completing the trials. Measurements generated by the script are operator-observed, separately labeled by clock type, rather than automated external probes or operational SLA statistics.

## Limitations and conclusions

The configuration audit establishes the design components and identifies remaining configuration review tasks. It does not establish actual high availability or prove encryption without corresponding route, ping and VPN evidence. With only one enterprise WAN router and access switch per site, the lab demonstrates carrier-path resilience, not protection against every potential single point of failure.

Use only actual captured results and report sample sizes, clock method and limitations in a professional portfolio.

**Snapshot provenance:** inspected local file `evans-lab(2).pkt` (Packet Tracer version 9.2.0.0470). The GitHub file was named `Enterprise-WAN.pkt` in the supplied repository screenshot; its current bytes have not been independently compared. This report should be updated if that repository file differs.
