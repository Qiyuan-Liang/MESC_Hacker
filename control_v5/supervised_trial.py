"""Mandatory: Do not modify ANY existing MES program, code, or installation file.

Explicit development trials. Each invocation performs only its named action;
no retry, compensation, automatic return, laser or PMT enable command exists.
"""
import argparse
import json
from controller import MesController

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("action", choices=["objective_plus_1", "ao_plus_1", "prepare_small_stack", "start_prepared_stack", "capture", "status"])
args = parser.parse_args()
c = MesController()
before = c.connect()
print("BEFORE", json.dumps(before))
if args.action == "objective_plus_1":
    response = c.focus_relative("objective", 1)
elif args.action == "ao_plus_1":
    response = c.focus_relative("ao", 1)
elif args.action == "prepare_small_stack":
    response = c.prepare_stack(c.snapshot["fastZUm"], 2, 3, 1)
elif args.action == "start_prepared_stack":
    response = c.start_stack()
elif args.action == "capture":
    response = c.capture()
else:
    response = c.status()
print("REPLY", json.dumps(response))
if response.get("pending"):
    print("TERMINAL", json.dumps(c.wait(timeout=60)))
print("AUDIT", c.session_directory)
