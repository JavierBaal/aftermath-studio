"""Command-line entry point.

Starts the MCP server (stdio) with the reading room served on localhost.
Not implemented yet.
"""

import sys


def main() -> int:
    print("Aftermath Studio is in early development. Nothing to run yet.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
