"""Stand-in for `SardiPing --api REQUEST RESPONSE`: echoes the request it received.

``FAKE_SARDIPING_CLOSED=1`` plays an application that is not running: it answers only when the request may start it.
``FAKE_SARDIPING_LOG`` names a file that gets one line per request.
A target (``operation``, ``id`` or ``name``) picks a scenario: off, no (not allowed), busy, budget, old (operation not
known), gone (id not known), boom, silent (no answer) and slow (no answer in time).
"""

import json
import os
import sys
import time
from pathlib import Path

_, flag, request_file, response_file = sys.argv
assert flag == "--api"
request = json.loads(Path(request_file).read_text(encoding="utf-8"))
op, args = request["op"], request["args"]
target = args.get("operation") or args.get("id") or args.get("name")
if os.environ.get("FAKE_SARDIPING_LOG"):  # the operations that really reached the application
    with open(os.environ["FAKE_SARDIPING_LOG"], "a", encoding="utf-8") as log:
        log.write(f"{op} wait={request['timeout_s']:g}\n")


def error(code, message, data=None):
    return {"ok": False, "error": {"code": code, "message": message, "data": data or {}}}


started = {}
if target == "silent":
    sys.exit(3)
if target == "slow":
    time.sleep(30)
if os.environ.get("FAKE_SARDIPING_CLOSED") == "1":
    if op == "app.status":
        answer = {"ok": True, "result": {"running": False, "version": "1.1.0", "api": 1}}
        Path(response_file).write_text(json.dumps(answer), encoding="utf-8")
        sys.exit(0)
    if request["start_app"] is not True:
        Path(response_file).write_text(json.dumps(error("not_running", "SardiPing is not running.")), encoding="utf-8")
        sys.exit(0)
    started = {"started_app": True, "pid": 4242}

answers = {
    "off": error("disabled", "Assistants are not allowed to use SardiPing: switch it on in Settings, Assistants."),
    "no": error("forbidden", "Assistants may not restart network cards: switch it on in Settings, Assistants."),
    "busy": error("busy", "A test is running: wait for it to finish before restarting the network."),
    "budget": error("budget", "size_mb: at most 500 MB for an assistant", {"max_mb": 500}),
    "old": error("unknown_operation", f"Unknown operation: {op}"),
    "gone": error("unknown_operation", "Unknown operation."),  # an id that does not exist
    "boom": error("internal", "Unexpected error; see sardiping.log."),
}
if target in answers:
    answer = answers[target]
elif op == "app.status":
    answer = {"ok": True, "result": {"running": True, "version": "1.1.0", "api": 1}}
else:
    answer = {"ok": True, "result": {"op": op, "args": args, "start_app": request["start_app"]}}
Path(response_file).write_text(json.dumps({**answer, **started}), encoding="utf-8")
