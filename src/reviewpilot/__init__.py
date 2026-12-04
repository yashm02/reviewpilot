"""ReviewPilot: an AI pull-request reviewer that verifies before it comments."""

__version__ = "0.1.0"


def main() -> None:
    import sys

    from reviewpilot.cli import main as cli_main

    sys.exit(cli_main())
