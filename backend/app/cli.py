"""Command line: `python -m app.cli scan-inbox` (manual inbox scan)."""
import argparse
import json

from .db import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser(prog="workspace")
    sub = parser.add_subparsers(dest="cmd", required=True)
    scan = sub.add_parser("scan-inbox", help="Read the inbox (read-only) and stage triage items")
    scan.add_argument("--unread", action="store_true", help="Recheck every unread message, not just new ones")
    args = parser.parse_args()

    if args.cmd == "scan-inbox":
        from .mail.scan import ScanError, scan_inbox

        with SessionLocal() as db:
            try:
                print(json.dumps(scan_inbox(db, unread=args.unread), indent=2))
            except ScanError as e:
                raise SystemExit(str(e)) from e


if __name__ == "__main__":
    main()
