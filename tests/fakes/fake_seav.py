"""Stand-in for `SeaV --api REQUEST RESPONSE`: echoes the request it received.

``FAKE_SEAV_LOG`` names a file that gets one line per request. A ``cv`` or ``id`` picks a scenario: conflict, locked,
nodata, denied, boom, silent (no answer) and slow (no answer in time). A deletion or a restore without ``confirm``
answers needs_confirmation, as SeaV does.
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
target = args.get("cv") or args.get("id")
if os.environ.get("FAKE_SEAV_LOG"):  # the operations that really reached the application
    with open(os.environ["FAKE_SEAV_LOG"], "a", encoding="utf-8") as log:
        log.write(op + "\n")


def error(code, message, details=None):
    return {"ok": False, "error": {"code": code, "message": message, "details": details}}


if target == "silent":
    sys.exit(3)
if target == "slow":
    time.sleep(30)

if op == "status.get":
    answer = {"ok": True, "result": {"app": {"name": "SeaV", "version": "0.2.0", "api": 1}, "revision": "abc"}}
elif target == "conflict":
    answer = error("conflict", "Les données ont changé.", {"revision": "def"})
elif target == "locked":
    answer = error("locked", "Une autre modification est en cours.")
elif target == "nodata":
    answer = error("not_configured", "SeaV n’a pas encore de données.")
elif target == "denied":
    answer = error("permission_denied", "Ce chemin n’est pas dans un dossier autorisé.")
elif target == "boom":
    answer = error("internal", "Erreur interne : KeyError.")
elif (
    op
    in (
        "document.delete",
        "document.delete_unique",
        "document.restore",
        "items.delete",
        "export.restore",
        "library.delete",
        "theme.delete",
    )
    and args.get("confirm") is not True
    and not args.get("list_backups")  # listing the backups of a CV changes nothing
):
    answer = {"ok": True, "result": {"done": False, "needs_confirmation": True, "message": "Rien n’a été changé."}}
else:
    answer = {
        "ok": True,
        "result": {"op": op, "args": args, "dry_run": request["dry_run"], "allow_dirs": request["allow_dirs"]},
    }
Path(response_file).write_text(json.dumps(answer), encoding="utf-8")
