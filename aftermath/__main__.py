"""Command-line entry point: ``python -m aftermath`` (or ``aftermath``) starts the MCP
server on stdio, the way the Claude desktop app launches it."""

import sys


def main() -> int:
    from aftermath.server import main as serve

    return serve()


if __name__ == "__main__":
    sys.exit(main())
