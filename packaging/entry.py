"""PyInstaller entry point: reefkit-bridge.exe runs the CLI, and ``reefkit-bridge.exe mcp`` serves MCP on stdio."""

import sys

from reefkit_bridge.cli import main

sys.exit(main())
