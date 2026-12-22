"""Stand-in for `CoralPick --api REQUEST RESPONSE`: echoes the request it received."""

import json
import sys
from pathlib import Path

_, flag, request_file, response_file = sys.argv
assert flag == "--api"
request = json.loads(Path(request_file).read_text(encoding="utf-8"))
if request["op"] == "info":
    answer = {"ok": True, "result": {"api": 1, "version": "1.1.0"}}
elif request["args"].get("name") == "missing":
    answer = {"ok": False, "error": {"code": "not_found", "message": "Palette inconnue"}}
elif request["args"].get("name") == "silent":
    sys.exit(3)
else:
    answer = {"ok": True, "result": request}
Path(response_file).write_text(json.dumps(answer), encoding="utf-8")
