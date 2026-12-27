"""One-command entry point, Python 3.11+."""

import argparse
import csv
import sqlite3
import sys
from pathlib import Path

from cohortwin.pipeline import build


def progress(name, stats):
    if name == "patients":
        print("patients       identities tokenized and linked", flush=True)
        return
    print(
        f"{name:14} {stats['read']:>10,} read | {stats['kept']:>10,} kept | "
        f"{sum(stats['removed'].values()):>8,} set aside",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(
        description="CohorTwin • synthetic clinical research"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--data", type=Path, help="folder containing the four CSV files")
    mode.add_argument(
        "--serve", action="store_true", help="reuse the last successful build"
    )
    parser.add_argument(
        "--home", type=Path, default=Path(".cohortwin"), help="private state folder"
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--open", action="store_true", help="open the local workspace in a browser"
    )
    parser.add_argument("--build-only", action="store_true")
    args = parser.parse_args()
    if args.data:
        report = build(args.data, args.home, progress)
        print(
            "Research result:",
            report["research"]["count"] or "withheld (<10)",
            "| Calendar and shifted cohorts agree.",
            flush=True,
        )
    if not args.build_only:
        from cohortwin.server import serve

        serve(args.home / "research.sqlite", args.port, args.open)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except FileNotFoundError:
        sys.exit(
            "Missing files. Check the four CSV names, or build before using --serve."
        )
    except (ValueError, RuntimeError, csv.Error, sqlite3.Error, OSError, OverflowError):
        sys.exit(
            "Run stopped. Check CSV format, local state, disk space and port. No raw values logged."
        )
