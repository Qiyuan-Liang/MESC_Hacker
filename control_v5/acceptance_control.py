"""Mandatory: Do not modify ANY existing MES program, code, or installation file.

Explicit supervised mock acceptance. Never enable illumination or replay an
action. Each named trial creates a new audited request. No automatic return.
"""
import argparse
import json
from pathlib import Path
from controller import MesController

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("trial", choices=["stack100", "cancel_stack", "negative_focus"])
a = p.parse_args()
c = MesController()
c.connect()
report = dict(trial=a.trial, before=c.snapshot.copy())
if a.trial == "negative_focus":
    report["objectiveRequest"] = c.focus_relative("objective", -1)
    report["objectiveTerminal"] = c.wait()
    report["aoRequest"] = c.focus_relative("ao", -1)
    report["aoTerminal"] = c.wait()
else:
    report["prepared"] = c.prepare_stack(c.snapshot["fastZUm"] - 50, 5, 21, 1)
    report["started"] = c.start_stack()
    print("Started exactly once", report["started"]["id"], flush=True)
    if a.trial == "cancel_stack":
        report["stopRequest"] = c.stop_owned()
    report["terminal"] = c.wait(timeout=120)
    if a.trial == "stack100":
        report["verified"] = c.verify_stack_result()
    elif report["terminal"]["lastResult"]["finished"]:
        raise RuntimeError("Cancellation trial finished naturally; cancellation not demonstrated")
report["after"] = c.snapshot
dest = c.session_directory / "acceptance.json"
dest.write_text(json.dumps(report, indent=2), encoding="utf-8")
print("PASS", a.trial, "report:", dest, flush=True)
if report.get("verified"):
    print(json.dumps(report["verified"], indent=2), flush=True)
