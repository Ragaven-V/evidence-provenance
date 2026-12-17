import sys

from .cli import main


def run() -> int:
    """Run the command line; a missing file or folder is reported in one line instead of a traceback."""
    try:
        return main()
    except FileNotFoundError as exc:
        print(f"error: file or folder not found: {exc.filename or exc}\n(check the name with `dir` and use the full path; put it in quotes if it has spaces)", file=sys.stderr)
        return 2


sys.exit(run())
