import sys
from typing import List, Optional, Tuple

from . import rules
from .checks import has_errors, render, run_checks
from .model import load_spans, show


def fail(line: str) -> int:
    sys.stderr.write(line + chr(10))
    return 2


def read(path: str) -> Optional[bytes]:
    try:
        if path == "-":
            return sys.stdin.buffer.read(rules.MAX_BYTES + 1)
        with open(path, "rb") as fh:
            return fh.read(rules.MAX_BYTES + 1)
    except OSError:
        return None


def parse_args(argv: List[str]) -> Optional[Tuple[int, bool, str]]:
    limit: Optional[int] = None
    show_values = False
    path: Optional[str] = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--max-repeat" and limit is None and i + 1 < len(argv):
            text = argv[i + 1]
            if not (text.isdigit() and text.isascii()) or not rules.MIN_REPEAT <= int(text) <= rules.MAX_REPEAT:
                return None
            limit = int(text)
            i += 2
        elif arg == "--show-values" and not show_values:
            show_values = True
            i += 1
        elif path is None and arg != "" and (arg == "-" or not arg.startswith("--")):
            path = arg
            i += 1
        else:
            return None
    if path is None:
        return None
    return (rules.DEFAULT_REPEAT if limit is None else limit), show_values, path


def main(argv: List[str]) -> int:
    parsed = parse_args(argv)
    if parsed is None:
        return fail(rules.USAGE)
    limit, show_values, path = parsed
    blob = read(path)
    if blob is None:
        return fail("error: %s: cannot read the file" % show(path))
    spans, problem = load_spans(blob)
    if spans is None:
        return fail("error: %s: %s" % (show(path), problem))
    report = run_checks(spans, limit, show_values)
    sys.stdout.write(render(report))
    return 1 if has_errors(report) else 0


def main_cli() -> int:
    return main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
