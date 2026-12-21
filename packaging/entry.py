"""PyInstaller entry point: reefkit-tools.exe runs the CLI, and ``reefkit-tools.exe mcp`` serves MCP on stdio."""

import sys

from reefkit_tools.cli import main

sys.exit(main())
