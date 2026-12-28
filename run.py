"""One-command entry point, Python 3.11+."""

import argparse
import csv
import getpass
import os
import sqlite3
import sys
import warnings
from pathlib import Path

from cohortwin.challenges import probe
from cohortwin.pipeline import InputError, build


def optional_planner(prompt):
    from cohortwin.openai_planner import DEFAULT_MODEL, OpenAIPlanner

    key = os.environ.pop("OPENAI_API_KEY", "").strip()
    if prompt and not key:
        if not sys.stdin.isatty():
            sys.exit("Use an interactive terminal for hidden input.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                key = getpass.getpass(
                    "OpenAI API key (hidden, Enter for offline mode): "
                ).strip()
            except (getpass.GetPassWarning, EOFError):
                sys.exit(
                    "Hidden input unavailable. Start without --ask-key for offline mode."
                )
    if key:
        print("OpenAI planning enabled. Choose Local rules for offline questions.")
        return OpenAIPlanner(key, os.getenv("OPENAI_MODEL", DEFAULT_MODEL))
    return None


def progress(name, stats):
    if name == "patients":
        print("patients       identities tokenized and linked", flush=True)
        return
    print(
        f"{name:14} {stats['read']:>10,} read | {stats['kept']:>10,} kept | "
        f"{sum(stats['removed'].values()):>8,} set aside",
        flush=True,
    )


def print_rules(files):
    print("\nRows affected by each rule (rules can overlap)")
    for source, info in files.items():
        for title, counts in (("set aside", info["removed"]), ("kept", info["rules"])):
            for rule, number in sorted(counts.items()):
                print(f"  {source:13} {title:10} {rule:24} {number:>10,}")


def print_probes():
    """Show the bad-input tests on temporary records, never on the research store."""
    print("\nBad-input tests")
    results = probe()
    for test in results:
        mark = "PASS" if test["passed"] else "FAIL"
        print(f"  {mark}  {test['title']:22} {test['detail']:52} {test['outcome']}")
    if not all(test["passed"] for test in results):
        raise RuntimeError("probe_failed")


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
    parser.add_argument(
        "--ask-key",
        action="store_true",
        help="prompt privately for an optional OpenAI key",
    )
    args = parser.parse_args()
    if args.data:
        report = build(args.data, args.home, progress)
        print_rules(report["files"])
        print_probes()
        print(
            "\nResearch result:",
            report["research"]["count"] or "withheld (<10)",
            "| Calendar and shifted cohorts agree.",
            flush=True,
        )
    if not args.build_only:
        from cohortwin.server import serve

        serve(
            args.home / "research.sqlite",
            args.port,
            args.open,
            optional_planner(args.ask_key),
        )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except InputError as problem:
        sys.exit(f"Run stopped. {problem}")
    except FileNotFoundError:
        sys.exit(
            "No finished build found. Run once with --data before using --serve."
        )
    except (ValueError, RuntimeError, csv.Error, sqlite3.Error, OSError, OverflowError):
        sys.exit(
            "Run stopped. Check CSV format, local state, disk space and port. No raw values logged."
        )
