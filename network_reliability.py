#!/usr/bin/env python3
"""Operator-assisted Packet Tracer WAN reliability logger and report generator.

Python 3.9+, standard library only. It does not SSH into Packet Tracer or create
network faults automatically: the operator marks observations in the simulator.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import ipaddress
import json
import math
import statistics
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Optional

OWNER = "Evans Adomah Fordjour"
VERSION = "1.0"
SCENARIOS = {
    "1": {
        "id": "WAN-01",
        "title": "Remote primary ISP failure",
        "precondition": "Both ISP paths UP. Confirm ISP-A is preferred.",
        "device": "ISP-A",
        "command": "configure terminal\ninterface GigabitEthernet0/1\nshutdown\nend",
        "restore": "configure terminal\ninterface GigabitEthernet0/1\nno shutdown\nend",
        "expected": "ISP-B: HQ next hop 172.16.2.2; BR next hop 172.16.2.5",
        "peer": "HQ peer 172.16.2.6; BR peer 172.16.2.1",
    },
    "2": {
        "id": "WAN-02",
        "title": "Branch primary uplink failure",
        "precondition": "Both ISP paths UP. Confirm ISP-A is preferred.",
        "device": "BR-WAN",
        "command": "configure terminal\ninterface GigabitEthernet0/1\nshutdown\nend",
        "restore": "configure terminal\ninterface GigabitEthernet0/1\nno shutdown\nend",
        "expected": "ISP-B: HQ next hop 172.16.2.2; BR next hop 172.16.2.5",
        "peer": "HQ peer 172.16.2.6; BR peer 172.16.2.1",
    },
    "3": {
        "id": "WAN-03",
        "title": "Backup ISP failure while primary is healthy",
        "precondition": "Both ISP paths UP. Confirm ISP-A is preferred.",
        "device": "ISP-B",
        "command": "configure terminal\ninterface GigabitEthernet0/1\nshutdown\nend",
        "restore": "configure terminal\ninterface GigabitEthernet0/1\nno shutdown\nend",
        "expected": "ISP-A remains preferred: HQ next hop 172.16.1.2; BR next hop 172.16.1.5",
        "peer": "HQ peer 172.16.1.6; BR peer 172.16.1.1",
    },
    "4": {
        "id": "WAN-04",
        "title": "Primary ISP restoration / failback",
        "precondition": "First shut ISP-A Gi0/1; confirm ISP-B carries traffic before starting.",
        "device": "ISP-A",
        "command": "configure terminal\ninterface GigabitEthernet0/1\nno shutdown\nend",
        "restore": "Leave ISP-A up; ensure ISP-B and both site uplinks are up.",
        "expected": "ISP-A preferred again: HQ next hop 172.16.1.2; BR next hop 172.16.1.5",
        "peer": "HQ peer 172.16.1.6; BR peer 172.16.1.1",
    },
}
EVENT_FIELDS = ["trial_id", "scenario_id", "clock_mode", "event", "clock_seconds", "logged_utc", "note"]
RESULT_FIELDS = [
    "trial_id", "scenario_id", "scenario", "source", "destination", "clock_mode", "status",
    "observed_outcome", "started_utc", "finished_utc", "baseline_verified", "path_status",
    "ipsec_status", "trigger_s", "first_timeout_s", "first_reply_s", "recovery_s",
    "detection_delay_s", "fault_to_recovery_s", "observed_outage_s", "first_reply_delay_s",
    "path_confirmation_delay_s", "replies", "timeouts", "sample_success_percent",
    "expected_route", "route_evidence", "evidence", "notes",
]


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def rounded(value):
    return None if value is None else round(value, 3)


def between(a, b):
    """Return b-a in seconds, or None when either endpoint is unobserved."""
    return None if a is None or b is None else rounded(max(0.0, b-a))


def summarize_trial(meta: dict, events: list[dict], *, aborted=False,
                    ipsec_status="NOT TESTED", route_evidence="", evidence="", notes="") -> dict:
    """Calculate timings from ordered observations; never invent absent data."""
    trigger_index = next((i for i, e in enumerate(events) if e["event"] == "TRIGGER"), None)
    trigger = events[trigger_index]["clock_seconds"] if trigger_index is not None else None
    post = events[trigger_index+1:] if trigger_index is not None else []
    probes = [e for e in post if e["event"] in ("REPLY", "TIMEOUT")]
    first_reply = next((e["clock_seconds"] for e in probes if e["event"] == "REPLY"), None)
    fail_index = next((i for i, e in enumerate(probes) if e["event"] == "TIMEOUT"), None)
    first_timeout = probes[fail_index]["clock_seconds"] if fail_index is not None else None
    recovery = next((e["clock_seconds"] for e in probes[fail_index+1:] if e["event"] == "REPLY"), None) if fail_index is not None else None
    path_events = [e for e in post if e["event"] in ("PATH_OK", "PATH_WRONG")]
    path_status = {"PATH_OK":"VERIFIED", "PATH_WRONG":"MISMATCH"}.get(path_events[-1]["event"],"NOT VERIFIED") if path_events else "NOT VERIFIED"
    path_time = next((e["clock_seconds"] for e in post if e["event"] == "PATH_OK"), None) if path_status == "VERIFIED" else None
    replies = sum(e["event"] == "REPLY" for e in probes)
    timeouts = len(probes)-replies

    if trigger is None:
        outcome = "NO FAULT TRIGGERED"
    elif not probes:
        outcome = "NO POST-TRIGGER SAMPLES"
    elif probes[-1]["event"] == "TIMEOUT":
        outcome = "UNRECOVERED AT LAST SAMPLE"
    elif fail_index is None:
        outcome = "NO OBSERVED LOSS"
    else:
        outcome = "RECOVERED"

    if aborted:
        status = "ABORTED"
    elif not meta["baseline_verified"]:
        status = "BLOCKED"
    elif trigger is None or not probes:
        status = "INCOMPLETE"
    elif path_status == "MISMATCH" or probes[-1]["event"] == "TIMEOUT":
        status = "FAIL"
    elif path_status != "VERIFIED":
        status = "INCOMPLETE"
    else:
        status = "PASS"

    return {
        **meta, "status":status, "observed_outcome":outcome, "finished_utc":utc_now(),
        "trigger_s":rounded(trigger), "first_timeout_s":rounded(first_timeout),
        "first_reply_s":rounded(first_reply), "recovery_s":rounded(recovery),
        "detection_delay_s":between(trigger, first_timeout),
        "fault_to_recovery_s":between(trigger, recovery),
        "observed_outage_s":between(first_timeout, recovery),
        "first_reply_delay_s":between(trigger, first_reply),
        "path_confirmation_delay_s":between(trigger,path_time),
        "replies":replies, "timeouts":timeouts,
        "sample_success_percent":round(replies/len(probes)*100,2) if probes else None,
        "path_status":path_status, "ipsec_status":ipsec_status, "route_evidence":route_evidence,
        "evidence":evidence, "notes":notes,
    }


def append_csv(path: Path, row: dict, fields: list[str]) -> None:
    exists = path.exists() and path.stat().st_size > 0
    with path.open("a", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        writer.writerow(row)


def atomic_write(path: Path, content: str) -> None:
    temp = path.with_name(path.name+".tmp")
    temp.write_text(content, encoding="utf-8")
    temp.replace(path)


def csv_safe(value):
    # Avoid spreadsheet formulas in free-text cells; numbers stay numeric.
    if isinstance(value,str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'"+value
    return value


def store_result(output: Path, result: dict) -> None:
    with (output/"trials.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(result, ensure_ascii=False, allow_nan=False)+"\n")


def read_results(output: Path) -> list[dict]:
    path = output/"trials.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def initialize(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output/"evidence").mkdir(exist_ok=True)
    if not (output/"events.csv").exists():
        with (output/"events.csv").open("w",encoding="utf-8",newline="") as f:
            csv.DictWriter(f, fieldnames=EVENT_FIELDS).writeheader()
    if not (output/"trials.jsonl").exists():
        (output/"trials.jsonl").touch()


def display_seconds(value):
    return "—" if value is None else f"{float(value):.3f} s"


def _esc(s):
    return html.escape(str(s if s is not None else "—"))


def clock_label(mode):
    return {"wall":"Operator wall-clock", "simulation":"Packet Tracer event time"}.get(mode,mode)


def generate_report(output: Path) -> tuple[Path, Path]:
    """Regenerate editable CSV and a self-contained local HTML report."""
    initialize(output)
    rows = read_results(output)
    # CSV is derived from durable JSONL. A failed/aborted run stays visible.
    tmp = output/"trial_results.csv.tmp"
    with tmp.open("w",encoding="utf-8-sig",newline="") as f:
        w = csv.DictWriter(f,fieldnames=RESULT_FIELDS,extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({key:csv_safe(r.get(key)) for key in RESULT_FIELDS})
    tmp.replace(output/"trial_results.csv")
    counts = Counter(r["status"] for r in rows)
    judged = counts["PASS"]+counts["FAIL"]
    rate = f"{counts['PASS']/judged*100:.1f}%" if judged else "—"
    replied = sum(r["replies"] for r in rows)
    lost = sum(r["timeouts"] for r in rows)
    sample_rate = f"{replied/(replied+lost)*100:.1f}%" if replied+lost else "—"

    # Never pool simulation time and wall-clock time into one mean.
    metrics = {}
    for mode in ("wall","simulation"):
        subset = [r for r in rows if r["clock_mode"]==mode and r["observed_outcome"]=="RECOVERED" and r.get("fault_to_recovery_s") is not None]
        recovery = [r["fault_to_recovery_s"] for r in subset]
        metrics[mode] = (statistics.mean(recovery) if recovery else None, len(recovery))
    def metric(title, val, detail):
        return f'<div class="metric"><div class="eyebrow">{_esc(title)}</div><strong>{_esc(val)}</strong><div class="quiet">{_esc(detail)}</div></div>'

    coverage = []
    for scenario in SCENARIOS.values():
        selected = [r for r in rows if r["scenario_id"]==scenario["id"]]
        st = Counter(r["status"] for r in selected)
        details = ", ".join(f"{n} {k.lower()}" for k,n in st.items()) if selected else "Not run"
        coverage.append(f'<tr><td>{_esc(scenario["id"])}</td><td><b>{_esc(scenario["title"])}</b><br><span class="quiet">{_esc(scenario["expected"])}</span></td><td>{len(selected)}</td><td>{_esc(details)}</td></tr>')

    timing_sections=[]
    for mode in ("wall","simulation"):
        timed=[r for r in rows if r["clock_mode"]==mode and r["observed_outcome"]=="RECOVERED" and r.get("fault_to_recovery_s") is not None]
        max_t=max([r["fault_to_recovery_s"] for r in timed],default=1.0) or 1.0
        bars=[]
        for r in timed:
            v=r["fault_to_recovery_s"]
            bars.append(f'<div class="barrow"><span>{_esc(r["scenario_id"])} · {_esc(r["trial_id"][-6:])}</span><div class="track"><div class="bar" style="width:{max(v/max_t*100,0):.3f}%"></div></div><b>{display_seconds(v)}</b></div>')
        timing_sections.append(f'<div class="timing"><h3>{_esc(clock_label(mode))}</h3>'+("".join(bars) if bars else '<p class="quiet">No completed observed-outage recovery measurements yet.</p>')+'</div>')

    details=[]
    for r in reversed(rows):
        st=r["status"]
        tag=st.lower()
        details.append(f"""<tr>
        <td><b>{_esc(r["scenario_id"])}</b><br><span class="quiet mono">{_esc(r["trial_id"])}</span></td>
        <td>{_esc(r["destination"])}<br><span class="quiet">{_esc(clock_label(r["clock_mode"]))}</span></td>
        <td><span class="pill {tag}">{_esc(st)}</span><br>{_esc(r["observed_outcome"])}</td>
        <td>{display_seconds(r["detection_delay_s"])}<br><span class="quiet">First reply: {display_seconds(r["first_reply_delay_s"])}</span></td>
        <td>{display_seconds(r["fault_to_recovery_s"])}</td>
        <td>{display_seconds(r["observed_outage_s"])}</td>
        <td>{display_seconds(r["path_confirmation_delay_s"])}</td>
        <td>{r["replies"]} / {r["timeouts"]}</td>
        <td>{_esc(r["path_status"])}<br><span class="quiet">{_esc(r["route_evidence"])}</span></td>
        <td>{_esc(r["ipsec_status"])}</td>
        <td>{_esc(r["evidence"])}<br><span class="quiet">{_esc(r["notes"])}</span></td></tr>""")
    empty='<tr><td colspan="11" class="empty">No trials recorded. Run the Python logger and perform a real Packet Tracer test.</td></tr>'

    doc=f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>WAN reliability validation</title><style>
    *{{box-sizing:border-box}} body{{margin:0;background:#f0f5f8;color:#183449;font-family:system-ui,-apple-system,Segoe UI,Arial,sans-serif;font-size:15px;line-height:1.55}}
    header{{background:#102839;color:#fff;padding:42px 6vw 35px}} header h1{{margin:8px 0;font-size:clamp(25px,4vw,42px);line-height:1.15}} header p{{color:#c6dde7;margin:6px 0}} .kicker{{color:#71d9d1;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;font-size:12px}}
    main{{max-width:1440px;margin:auto;padding:28px 4vw 48px}} .notice,section{{background:#fff;border:1px solid #d6e2e8;border-radius:13px;padding:22px;margin:0 0 22px}}
    .notice{{border-left:5px solid #0a8689;background:#f4fbfa}} h2{{margin:0 0 15px;font-size:22px}} h3{{font-size:16px;margin:0 0 12px;color:#235b6b}}
    .metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(185px,1fr));gap:14px;margin:0 0 22px}}
    .metric{{background:white;border:1px solid #d6e2e8;border-radius:12px;padding:17px}} .metric strong{{display:block;font-size:29px;color:#087b80;margin:5px 0}}
    .quiet{{font-size:12px;color:#536d7a;overflow-wrap:anywhere}} .eyebrow{{text-transform:uppercase;font-size:11px;font-weight:700;color:#436171;letter-spacing:.5px}}
    .tablewrap{{overflow:auto}} table{{width:100%;border-collapse:collapse;text-align:left;font-size:13px;min-width:650px}} th{{background:#102839;color:white;position:sticky;top:0;white-space:nowrap}} td,th{{padding:12px 10px;border-bottom:1px solid #d6e2e8;vertical-align:top}} tr:nth-child(even) td{{background:#f6f9fb}} .mono{{font-family:monospace}}
    .pill{{display:inline-block;border-radius:99px;padding:3px 8px;background:#e7edf0;font-weight:700;font-size:11px;white-space:nowrap;margin-bottom:4px}} .pass{{background:#d9f1e6;color:#155e47}} .fail{{background:#fce3e3;color:#a73232}} .incomplete,.blocked{{background:#fff0d8;color:#8a5700}}
    .timing{{border:1px solid #d6e2e8;border-radius:10px;padding:16px;margin-top:10px}} .barrow{{display:grid;grid-template-columns:145px minmax(40px,1fr) 105px;gap:10px;align-items:center;margin:12px 0;font-size:13px}} .track{{height:17px;background:#e2ebef;border-radius:4px;overflow:hidden}} .bar{{height:100%;background:#087f83;border-radius:4px}} .empty{{color:#587481; padding:24px}}
    .cols{{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:16px}} ul{{padding-left:20px}} a{{color:#087f83}} footer{{color:#536d7a;font-size:12px;padding:5px 0}} @media print{{body{{background:white}}header{{print-color-adjust:exact}}main{{padding:8px}}section{{break-inside:avoid}}.tablewrap{{overflow:visible}}table{{min-width:0;font-size:9px}}}}
    </style></head><body><header><div class="kicker">Network engineering portfolio · Dual-provider WAN</div><h1>Network reliability validation</h1><p>{_esc(OWNER)} · Cisco Packet Tracer · Python evidence logger</p><p>Generated {_esc(utc_now())}</p></header><main>
    <div class="notice"><b>Measurement method:</b> operator-entered observations from the simulator, recorded by Python. Values are not host-network probes or production SLA statistics. No synthetic outcomes are stored. Route confirmation and IPsec are separate from reachability.</div>
    <div class="metrics">
    {metric("Recorded trials",len(rows),"Includes blocked and aborted trials")}
    {metric("Pass rate",rate,f"{counts['PASS']} pass / {counts['FAIL']} fail; excludes unfinished")}
    {metric("Observed probe replies",sample_rate,f"{replied} replies / {lost} timeouts; not uptime")}
    {metric("Mean recovery · wall",display_seconds(metrics['wall'][0]),f"n={metrics['wall'][1]} recovered outage trials")}
    {metric("Mean recovery · simulation",display_seconds(metrics['simulation'][0]),f"n={metrics['simulation'][1]} recovered outage trials")}
    </div>
    <section><h2>Scenario coverage</h2><div class="tablewrap"><table><thead><tr><th>ID</th><th>Scenario & expected route</th><th>Trials</th><th>Result</th></tr></thead><tbody>{''.join(coverage)}</tbody></table></div></section>
    <section><h2>Fault-to-first-recovery measurement</h2><p class="quiet">Includes trials with an observed timeout followed by recovery and final reachability. No-loss and unrecovered trials are not assigned artificial zero recovery times.</p>{''.join(timing_sections)}</section>
    <section><h2>Recorded validation trials</h2><p class="quiet">Recovery is fault marker to first reply after an observed timeout. Observed outage is first timeout to first subsequent reply. Route confirmation is the operator's verification delay, not exact OSPF protocol convergence time.</p><div class="tablewrap"><table><thead><tr><th>Trial</th><th>Destination / clock</th><th>Outcome</th><th>Detection / first reply</th><th>Recovery</th><th>Observed outage</th><th>Route confirmation</th><th>Reply / timeout</th><th>Route evidence</th><th>IPsec evidence</th><th>Files / notes</th></tr></thead><tbody>{''.join(details) or empty}</tbody></table></div></section>
    <section><h2>Interpretation and evidence</h2><div class="cols"><div><h3>How status is determined</h3><ul><li>PASS: baseline verified, last probe replies, expected route verified.</li><li>FAIL: last observed probe times out or route mismatch.</li><li>BLOCKED: baseline not confirmed; no fault injected.</li><li>INCOMPLETE / ABORTED: insufficient observations or trial interrupted.</li></ul></div><div><h3>Files</h3><ul><li><a href="trial_results.csv">trial_results.csv</a> — editable result export</li><li><a href="events.csv">events.csv</a> — timestamped raw event log</li><li>evidence/ — add screenshots and copied CLI output</li><li>trials.jsonl — original trial summaries</li></ul></div></div><p class="quiet">IPsec is a separately reported operator check; PASS here means connectivity and path verification, not proof of encryption. A no-observed-loss trial cannot establish zero downtime. Manual wall-clock measurements include human reaction and simulator scheduling. Do not mix simulation and wall-clock results.</p></section>
    <footer>Generated locally by network_reliability.py {VERSION} · No external assets or network services required.</footer></main></body></html>"""
    atomic_write(output/"validation_report.html",doc)
    return output/"trial_results.csv",output/"validation_report.html"


def choose(question: str, choices: set[str]) -> str:
    while True:
        v=input(question).strip().lower()
        if v in choices:
            return v
        print("Choose one of:",", ".join(sorted(choices)))


def ask_destination() -> str:
    net=ipaddress.ip_network("10.20.20.0/24")
    while True:
        ip=input("Enter actual HQ-APP IPv4 address from ipconfig (or gateway 10.20.20.1 for routed-only test): ").strip()
        try:
            addr=ipaddress.ip_address(ip)
            if addr not in net or addr in (net.network_address,net.broadcast_address):
                raise ValueError
            return str(addr)
        except ValueError:
            print("Use a valid host IPv4 address in HQ VLAN20 (10.20.20.0/24).")


class EventLogger:
    def __init__(self, output: Path, meta: dict):
        self.output=output
        self.meta=meta
        self.started=time.perf_counter()
        self.events=[]
        self.previous=None
    def add(self, event: str, note="", timed=True):
        if not timed:
            stamp=None
        elif self.meta["clock_mode"]=="wall":
            stamp=time.perf_counter()-self.started
        else:
            while True:
                raw=input("Packet Tracer simulation event time (seconds): ").strip()
                try:
                    stamp=float(raw)
                    if not math.isfinite(stamp) or stamp<0 or (self.previous is not None and stamp<self.previous):
                        raise ValueError
                    break
                except ValueError:
                    print("Use a finite, non-negative time not earlier than the previous event. Do not reset the simulator mid-trial.")
        if stamp is not None:
            self.previous=stamp
        record={"trial_id":self.meta["trial_id"],"scenario_id":self.meta["scenario_id"],
                "clock_mode":self.meta["clock_mode"],"event":event,
                "clock_seconds":stamp,"logged_utc":utc_now(),"note":note}
        self.events.append(record)
        append_csv(self.output/"events.csv",{k:csv_safe(v) for k,v in record.items()},EVENT_FIELDS)
        if stamp is not None:
            first=next((e["clock_seconds"] for e in self.events if e["event"]=="TRIGGER"),None)
            relative=f" | trigger +{max(0,stamp-first):.3f}s" if first is not None else ""
            print(f"  Logged {event}: {stamp:.3f}s{relative}")


def run_trial(output: Path, scenario: dict) -> None:
    print("\n"+"="*66)
    print(scenario["id"],scenario["title"])
    print("Precondition:",scenario["precondition"])
    print("Expected route:",scenario["expected"])
    dest=ask_destination()
    mode="wall" if choose("\nClock: [w] wall-clock (reaction time included), [s] simulation event time: ",{"w","s"})=="w" else "simulation"
    print(f"On BR-USER run: ping {dest}")
    print("On BOTH site routers run show ip route and identify the current remote LAN next hop.")
    base=choose("Baseline ping successful and required starting path verified? [y/n]: ",{"y","n"})=="y"
    meta={"trial_id":dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:6],
          "scenario_id":scenario["id"],"scenario":scenario["title"],"source":"BR-USER",
          "destination":dest,"clock_mode":mode,"started_utc":utc_now(),
          "baseline_verified":base,"expected_route":scenario["expected"]}
    log=EventLogger(output,meta)
    aborted=False
    ipsec="NOT TESTED"
    route_evidence=evidence=notes=""
    log.add("BASELINE_OK" if base else "BASELINE_FAILED",timed=False)
    try:
        if base:
            print(f"\nFAULT / RESTORATION COMMAND on {scenario['device']}:\n{scenario['command']}")
            print("\nKeep probe and router windows ready. In simulator mode use the same event-clock reference throughout.")
            input("Execute the last change in Packet Tracer, then press Enter immediately to mark the trigger. ")
            log.add("TRIGGER")
            print(f"\nRepeat ping {dest} from BR-USER, or use periodic ICMP PDUs in Simulation Mode.")
            print("Enter a mark for EACH observed reply/timeout, not an assumed result.")
            print("  u = successful reply    d = timed-out reply")
            print("  p = expected path confirmed on both WAN routers")
            print("  m = route mismatch found")
            print("  e = end trial           x = abort")
            while True:
                op=choose("Event [u/d/p/m/e/x]: ",{"u","d","p","m","e","x"})
                if op in ("e","x"):
                    aborted=op=="x"
                    break
                label={"u":"REPLY","d":"TIMEOUT","p":"PATH_OK","m":"PATH_WRONG"}[op]
                log.add(label)
            if not aborted:
                print("\nExpected peer if IPsec is tested:",scenario["peer"])
                print("Generate protected traffic, then inspect show crypto isakmp sa and show crypto ipsec sa on BOTH site routers.")
                ipsec={"y":"VERIFIED","n":"FAILED","s":"NOT TESTED"}[choose("Did correct peer and protected counters verify? [y/n/s(skip)]: ",{"y","n","s"})]
                route_evidence=input("Observed HQ and BR next hops / routing evidence (blank if not checked): ").strip()
                evidence=input("Screenshot or CLI output filename(s), stored in results/evidence (optional): ").strip()
                notes=input("Additional observations (optional): ").strip()
        else:
            print("Baseline not verified. No fault should be injected. Recording BLOCKED.")
            notes=input("Why could baseline not be verified? ").strip()
    except (KeyboardInterrupt, EOFError):
        aborted=True
        print("\nTrial interrupted. Recording ABORTED; restore the link manually.")
    log.add("ABORT" if aborted else "END",timed=False)
    result=summarize_trial(meta,log.events,aborted=aborted,ipsec_status=ipsec,route_evidence=route_evidence,evidence=evidence,notes=notes)
    store_result(output,result)
    _,report=generate_report(output)
    print("\nTRIAL SAVED:",meta["trial_id"],result["status"],result["observed_outcome"])
    print("Fault to recovery:",display_seconds(result["fault_to_recovery_s"]))
    print("Observed outage:",display_seconds(result["observed_outage_s"]))
    print("Route confirmation delay:",display_seconds(result["path_confirmation_delay_s"]))
    print("Report:",report)
    if base:
        print(f"\nRESTORE normal topology on {scenario['device']}:\n{scenario['restore']}")
        print("Verify both WAN links and route baseline before the next trial.")


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=Path(__file__).resolve().parent/"results",
                        help="Directory for evidence and reports (default: results beside this script).")
    parser.add_argument("--report",action="store_true",help="Regenerate reports only, without entering a trial.")
    parser.add_argument("--list",action="store_true",help="List available test scenarios.")
    args=parser.parse_args()
    output=args.output.resolve()
    if args.list:
        for k,v in SCENARIOS.items():
            print(k,v["id"],v["title"])
        return 0
    initialize(output)
    generate_report(output)
    if args.report:
        print("Generated:",output/"validation_report.html")
        return 0
    print(f"\nWAN RELIABILITY LOGGER · {OWNER}")
    print("Packet Tracer lab operator console. No simulated device is modified by Python.")
    print("Results:",output)
    while True:
        print("\nSelect a scenario:")
        for k,v in SCENARIOS.items():
            print(f"  {k}. {v['id']} - {v['title']}")
        print("  r. Regenerate HTML and CSV reports\n  q. Exit")
        try:
            op=choose("Choice: ",set(SCENARIOS)|{"r","q"})
            if op=="q":
                print("Saved report:",output/"validation_report.html")
                return 0
            if op=="r":
                generate_report(output)
                print("Generated:",output/"validation_report.html")
            else:
                run_trial(output,SCENARIOS[op])
        except (KeyboardInterrupt,EOFError):
            print("\nExiting. Already recorded events remain in events.csv.")
            return 0

if __name__=="__main__":
    raise SystemExit(main())
