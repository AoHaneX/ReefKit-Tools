"""Stand-in for shrimpit-mcp: same command line (--version, --allow-dir) and the same tool names, no image work."""

import argparse
import os
import sys
import time
from typing import Any

from mcp.server import MCPServer

parser = argparse.ArgumentParser()
parser.add_argument("--version", action="store_true")
parser.add_argument("--fake-version", default="1.3.0")
parser.add_argument("--mode", default="ok", choices=["ok", "crash", "slow", "noisy"])
parser.add_argument("--allow-dir", nargs="+", action="extend", default=[])
parser.add_argument("--pidfile")
args, _ = parser.parse_known_args()
if args.version:
    print(f"shrimpit-mcp {args.fake_version}")
    sys.exit(0)

if args.pidfile:
    with open(args.pidfile, "w") as handle:
        handle.write(str(os.getpid()))

server = MCPServer("shrimpit", version=args.fake_version)


def batch(operation: str, inputs: list[str], suffix: str, **extra: Any) -> dict[str, Any]:
    if args.mode == "crash":
        os._exit(3)  # the process dies in the middle of a call
    if args.mode == "slow":
        time.sleep(30)
    if args.mode == "noisy":
        print("garbage on stdout from a misbehaving child")  # must never reach ReefKit Tools's own stdout
    return {
        "operation": operation,
        "total": len(inputs),
        "succeeded": len(inputs),
        "failed": 0,
        "allowed": args.allow_dir,
        "results": [{"source": p, "ok": True, "output": p + suffix, "error": None, **extra} for p in inputs],
    }


@server.tool()
def shrimpit_info() -> dict[str, Any]:
    return {"version": args.fake_version, "input_folders": args.allow_dir, "formats": ["JPEG", "PNG", "WEBP"]}


@server.tool()
def shrimpit_compress_images(
    inputs: list[str],
    quality: int = 80,
    output_format: str | None = None,
    recursive: bool = False,
    output_dir: str | None = None,
) -> dict[str, Any]:
    return batch("compress", inputs, "-min", quality=quality)


@server.tool()
def shrimpit_convert_images(
    inputs: list[str], output_format: str, quality: int = 80, output_dir: str | None = None
) -> dict[str, Any]:
    return batch("convert", inputs, "." + output_format.lower(), format=output_format)


@server.tool()
def shrimpit_resize_images(inputs: list[str], width: int) -> dict[str, Any]:
    return batch("resize", inputs, "-resized")


@server.tool()
def shrimpit_upscale_images(inputs: list[str], scale: int = 2) -> dict[str, Any]:
    return batch("upscale", inputs, f"-x{scale}")


if __name__ == "__main__":
    server.run("stdio")
