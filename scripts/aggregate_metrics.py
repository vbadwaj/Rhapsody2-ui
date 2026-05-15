                      
"""
Aggregate job metrics from disk (no database).

Scans:
  - $DATA_ROOT/jobs/*/status.json  → rhapsody / diamond custom jobs
  - $DATA_ROOT/metrics/events.jsonl → legacy job submissions
  - $DATA_ROOT/metrics/page_views.jsonl → SPA page views (if enabled)

Usage:
  python scripts/aggregate_metrics.py
  DATA_ROOT=/path/to/data python scripts/aggregate_metrics.py --json
  python scripts/aggregate_metrics.py --write-summary
"""

from __future__ import annotations

import argparse
import json
import os
import sys

                             
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_BACKEND = os.path.join(_REPO_ROOT, "backend")
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)

                                                  
try:
    from pathlib import Path
    from dotenv import load_dotenv

    load_dotenv(Path(_REPO_ROOT) / ".env")
    load_dotenv(Path(_REPO_ROOT) / ".env.backend")
except ImportError:
    pass

from services.metrics import aggregate_metrics, format_report, write_summary              


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate Rhapsody UI metrics from filesystem.")
    parser.add_argument(
        "--data-root",
        default=os.getenv("DATA_ROOT", "./data"),
        help="Job data root (default: DATA_ROOT env or sat-mutagen-data)",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text report")
    parser.add_argument(
        "--write-summary",
        action="store_true",
        help="Write metrics/summary.json under DATA_ROOT",
    )
    args = parser.parse_args()

    data_root = os.path.abspath(args.data_root)
    if not os.path.isdir(data_root):
        print(f"error: DATA_ROOT is not a directory: {data_root}", file=sys.stderr)
        return 1

    summary = aggregate_metrics(data_root)
    if args.write_summary:
        path = write_summary(data_root, summary)
        print(f"Wrote {path}", file=sys.stderr)

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(format_report(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
