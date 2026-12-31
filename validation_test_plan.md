# Enterprise WAN — Live Validation Test Plan

**Purpose:** demonstrate the reliability and security behaviour of a simulated dual-carrier network through repeatable fault injection and evidence collection.

## 1. Prepare and verify the baseline

Before injecting faults, save a backup copy of the Packet Tracer project. Confirm both WAN paths are healthy unless the scenario requires a particular degraded starting state.

| ID | Test | How to test | Expected outcome | Actual outcome |
|---|---|---|---|---|
| BASE-01 | DHCP at HQ | HQ-ADMIN and HQ-APP: Desktop → Command Prompt → ipconfig | Addresses in 10.20.10.100–199 and 10.20.20.100–199, correct gateways | Pending |
| BASE-02 | DHCP at branch | BR-USER and PC3: ipconfig | Addresses in 10.30.10.100–199 and 10.30.20.100–199, correct gateways | Pending |
| BASE-03 | OSPF baseline | On HQ-WAN and BR-WAN: show ip ospf neighbor; show ip route | Two active WAN neighbours with ISP-A preferred for remote LAN routes | Pending |
| BASE-04 | End-to-end connectivity | BR-USER → ping actual HQ-APP IPv4 address in 10.20.20.0/24 | Successful replies | Pending |
| SEC-01 | Branch ACL | BR-USER → ping HQ-ADMIN and HQ management address | Blocked by the intended ACL; HQ-APP remains reachable | Pending |
| SEC-02 | SSH management | HQ-ADMIN → SSH to BR-SW at 10.30.99.2 | Successful login using lab credentials; no credentials in screenshot | Pending |
| SVC-01 | Optional server services | After correcting server placement, test DNS and HTTP from a permitted endpoint | DNS resolves configured record; correct web page displays | Pending |
| VPN-01 | IPsec primary path | Generate inter-site traffic; show crypto isakmp sa and show crypto ipsec sa on both WAN routers | Correct primary peer SA and increasing protected-packet counters | Pending |

**Destination:** the actual DHCP-assigned HQ-APP address, verified using ipconfig. An HQ VLAN20 gateway ping (10.20.20.1) can test routed reachability only, not an application. The branch ACL deliberately blocks access to HQ admin and management networks from BR-USER.

## 2. Controlled fault trials

Run `python network_reliability.py` using the project folder. Choose the scenario number shown below and record observed events. Repeat at least three times per scenario, using a consistent clock and probe sampling method.

| Test ID | Menu | Change on device | Expected HQ next hop | Expected BR next hop |
|---|---:|---|---|---|
| WAN-01 | 1 | ISP-A Gi0/1 shutdown | 172.16.2.2 | 172.16.2.5 |
| WAN-02 | 2 | BR-WAN Gi0/1 shutdown | 172.16.2.2 | 172.16.2.5 |
| WAN-03 | 3 | ISP-B Gi0/1 shutdown, ISP-A healthy | 172.16.1.2 | 172.16.1.5 |
| WAN-04 | 4 | Start with ISP-A Gi0/1 down and back-up confirmed; restore ISP-A Gi0/1 | 172.16.1.2 | 172.16.1.5 |

For example, WAN-01 uses the following on ISP-A:

```cisco
configure terminal
interface GigabitEthernet0/1
shutdown
end
```

Mark the trigger in Python immediately; record the observed replies, timeouts and route confirmation using the tool's event keys.

| Event key | Meaning |
|---|---|
| d | Actual ping timeout |
| u | Actual successful ping reply |
| p | Expected route confirmed on both WAN routers |
| m | Route mismatch observed |
| e | Finish and save the trial |
| x | Abort |

Verify the route on both WAN routers:

```cisco
show ip route
show ip ospf neighbor
```

Confirm HQ uses the expected next hop for 10.30.10.0/24 and BR uses the expected next hop for 10.20.20.0/24. Use `p` only once those expected routes have been observed. If testing IPsec, generate sufficient protected traffic and capture counters on both devices.

### Restoration

After each failure test, restore the shutdown interface using `no shutdown` and verify baseline routes before beginning the next test. WAN-04 itself is a restoration test.

### Pass criteria

A WAN scenario passes when the initial ping and required starting route succeed, the last sampled post-trigger ping succeeds, and the expected route is verified. An observed timeout followed by recovery receives a measured recovery duration. A trial with no sampled timeout is recorded as **NO OBSERVED LOSS**; no zero downtime or recovery value is fabricated. Incomplete, failed, blocked and aborted runs remain visible.

## 3. Metrics and methodology

| Metric | Method |
|---|---|
| Detection delay | First recorded timeout minus trigger marker |
| Fault-to-recovery | First reply following a recorded timeout minus trigger marker |
| Observed outage | First subsequent reply minus first recorded timeout |
| Route confirmation delay | First confirmed expected path minus trigger marker |
| Probe success rate | Recorded successful replies divided by all recorded post-trigger probes |

Use the same timing mode for comparisons. Operator wall-clock measurements include human reaction/switching delay and simulator scheduling; simulator event time is appropriate only when event timestamps can be identified. Route-confirmation delay is not an exact OSPF protocol timer. Observed probe success is not a production availability percentage.

## 4. Actual evidence checklist

For each completed scenario collect:

- Screenshot of baseline route selection and destination ping.
- Screenshot or CLI output showing the injected interface state.
- Route table and successful ping after reroute.
- Restored baseline route table.
- Optional correct IPsec peer and increasing encrypt/decrypt counters on both site routers.
- Generated CSV and HTML results using the real entered timestamps.
- Any unexpected observations, including failed tests.

Suggested file names: `WAN01-before.png`, `WAN01-backup-route.png`, `WAN01-recovered.png`, and `WAN01-ipsec.txt`. Keep screenshots and CLI text in the Python project's `results/evidence/` folder and identify them when saving a trial.

## 5. Results

All runtime tests are pending until executed and documented. The [configuration validation report](validation_report.md) records the offline inspection and software-test status. Use the Python-generated reports for numerical results; never substitute unit-test values or illustrative results for actual measurements.
