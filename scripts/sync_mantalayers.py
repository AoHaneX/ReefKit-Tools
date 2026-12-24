"""Refreshes the tool catalogue of the Manta Layers connector from a sibling Manta Layers checkout.

Usage: python scripts/sync_mantalayers.py [--source ..\\apps\\Mantalayers] [--python <python of that checkout>]
The catalogue is the output of ``python -m app.assistant tools --schema`` (names, permissions, descriptions, JSON
schemas); the contract test compares it with the real server, so a forgotten refresh fails the tests.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "src" / "reefkit_tools" / "connectors" / "mantalayers_catalog.py"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(ROOT.parent / "apps" / "Mantalayers"))
    parser.add_argument("--python", help="interpreter with Manta Layers' dependencies (default: its .venv)")
    args = parser.parse_args()
    source = Path(args.source).resolve()
    python = args.python or str(source / ".venv" / ("Scripts" if os.name == "nt" else "bin") / "python")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}

    def run(*arguments: str) -> str:
        done = subprocess.run([python, "-m", "app.assistant", *arguments], cwd=source, env=env, capture_output=True)
        if done.returncode:
            sys.exit(done.stderr.decode("utf-8", "replace"))
        return done.stdout.decode("utf-8")

    tools = json.loads(run("tools", "--schema"))
    info = json.loads(run("call", "mantalayers_info"))
    text = (
        '"""Tool catalogue of the Manta Layers MCP server (generated: do not edit, run scripts/sync_mantalayers.py)."""\n\n'
        "import json\n\n"
        f"CONTRACT = {info['contract']}\n"
        f"SERVER_VERSION = {info['version']!r}\n"
        f"TOOLS = json.loads(r'''{json.dumps(tools, ensure_ascii=False, indent=1)}''')\n"
    )
    assert "'''" not in json.dumps(tools), "the catalogue contains a triple quote"
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(tools)} tools, contract {info['contract']}, server {info['version']} -> {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
