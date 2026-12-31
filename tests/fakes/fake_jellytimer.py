"""Stand-in for `JellyTimer --api REQUEST RESPONSE`: echoes the request it received.

``FAKE_JELLYTIMER_CLOSED=1`` plays an application that is not running: it answers only when the request may start it.
``FAKE_JELLYTIMER_LOG`` names a file that gets one line per request.
A target id picks a scenario: missing, twin, off, boom, silent (no answer) and slow (no answer in time).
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
target = args.get("id")
if os.environ.get("FAKE_JELLYTIMER_LOG"):  # the operations that really reached the application
    with open(os.environ["FAKE_JELLYTIMER_LOG"], "a", encoding="utf-8") as log:
        log.write(op + "\n")


def error(code, message, data=None):
    return {"ok": False, "error": {"code": code, "message": message, "data": data}}


started = {}
if target == "silent":
    sys.exit(3)
if target == "slow":
    time.sleep(30)
if os.environ.get("FAKE_JELLYTIMER_CLOSED") == "1":
    if op == "app.status":
        answer = {"ok": True, "result": {"running": False, "version": "1.0.0", "api": 1}}
        Path(response_file).write_text(json.dumps(answer), encoding="utf-8")
        sys.exit(0)
    if request["start_app"] is not True:
        Path(response_file).write_text(json.dumps(error("not_running", "JellyTimer is not running.")), encoding="utf-8")
        sys.exit(0)
    started = {"started_app": True, "pid": 4242}

if target == "missing":
    answer = error("not_found", "timer: nothing matches « x ».", {"available": [{"id": "t1", "name": "Thé"}]})
elif target == "twin":
    answer = error("ambiguous", "alarm: several match.", {"candidates": [{"id": "a1"}, {"id": "a2"}]})
elif target == "off":
    answer = error("disabled", "Assistants are not allowed to drive JellyTimer.")
elif target == "boom":
    answer = error("internal", "Unexpected error; see jellytimer.log.")
elif op.endswith(".delete") and args.get("confirm") is not True:
    answer = {"ok": True, "result": {"done": False, "needs_confirmation": True, "action": op, "preview": {}}}
elif op == "history.export":
    answer = {"ok": True, "result": {"format": args["format"], "count": 2, "truncated": False, "content": "a;b\n1;é\n"}}
elif op == "stopwatch.export":
    answer = {"ok": True, "result": {"format": args["format"], "laps": 2, "content": "1  00:01.00\n2  00:02.00\n"}}
elif op == "app.status":
    answer = {"ok": True, "result": {"running": True, "version": "1.0.0", "api": 1}}
else:
    answer = {"ok": True, "result": {"op": op, "args": args, "start_app": request["start_app"]}}
Path(response_file).write_text(json.dumps({**answer, **started}), encoding="utf-8")
