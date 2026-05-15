"""
Filesystem-based metrics (no database).

- Custom jobs: scan DATA_ROOT/jobs/*/status.json (job_kind: rhapsody | diamond)
- Legacy jobs: append-only DATA_ROOT/metrics/events.jsonl (job.submitted, kind=legacy)
- Page views: append-only DATA_ROOT/metrics/page_views.jsonl (optional SPA beacon)
"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


TERMINAL_STATUSES = frozenset({"completed", "failed"})
ACTIVE_STATUSES = frozenset({"processing", "queued", "queued_for_batch"})


def metrics_dir(data_root: str) -> str:
    return os.path.join(data_root, "metrics")


def events_path(data_root: str) -> str:
    return os.path.join(metrics_dir(data_root), "events.jsonl")


def page_views_path(data_root: str) -> str:
    return os.path.join(metrics_dir(data_root), "page_views.jsonl")


def summary_path(data_root: str) -> str:
    return os.path.join(metrics_dir(data_root), "summary.json")


def infer_job_kind(data: Dict[str, Any]) -> str:
    """Resolve rhapsody | diamond from status.json (explicit field or uniprot_id)."""
    kind = (data.get("job_kind") or "").strip().lower()
    if kind in ("rhapsody", "diamond"):
        return kind
    if data.get("uniprot_id") and str(data["uniprot_id"]).strip():
        return "rhapsody"
    return "diamond"


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        s = str(ts).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _duration_seconds(created_at: Optional[str], completed_at: Optional[str]) -> Optional[float]:
    start = _parse_iso(created_at)
    end = _parse_iso(completed_at)
    if not start or not end:
        return None
    return max(0.0, (end - start).total_seconds())


def append_jsonl(path: str, record: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = json.dumps(record, separators=(",", ":"), default=str)
    with open(path, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def record_event(
    data_root: str,
    event: str,
    *,
    kind: str,
    job_id: Optional[str] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    rec = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "kind": kind,
    }
    if job_id:
        rec["job_id"] = job_id
    if extra:
        rec.update(extra)
    append_jsonl(events_path(data_root), rec)


def record_page_view(data_root: str, path: str, route_name: Optional[str] = None) -> None:
    append_jsonl(
        page_views_path(data_root),
        {
            "ts": datetime.now(timezone.utc).isoformat(),
            "path": path or "/",
            "route": route_name or "",
        },
    )


def _read_jsonl(path: str) -> List[Dict[str, Any]]:
    if not os.path.isfile(path):
        return []
    rows: List[Dict[str, Any]] = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except OSError:
        pass
    return rows


def scan_custom_jobs(data_root: str) -> List[Dict[str, Any]]:
    """Load one record per job directory from status.json."""
    jobs_root = os.path.join(data_root, "jobs")
    if not os.path.isdir(jobs_root):
        return []
    out: List[Dict[str, Any]] = []
    for entry in os.scandir(jobs_root):
        if not entry.is_dir():
            continue
        status_path = os.path.join(entry.path, "status.json")
        if not os.path.isfile(status_path):
            continue
        try:
            with open(status_path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        data.setdefault("job_id", data.get("job_id") or entry.name)
        data["job_kind"] = infer_job_kind(data)
        out.append(data)
    return out


def _job_bucket_counts(jobs: List[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    """Per kind: total, by status, active."""
    kinds = ("rhapsody", "diamond")
    result: Dict[str, Dict[str, int]] = {
        k: {"total": 0, "completed": 0, "failed": 0, "active": 0}
        for k in kinds
    }
    for data in jobs:
        kind = infer_job_kind(data)
        if kind not in result:
            continue
        result[kind]["total"] += 1
        st = (data.get("status") or "").strip().lower()
        if st == "completed":
            result[kind]["completed"] += 1
        elif st == "failed":
            result[kind]["failed"] += 1
        elif st in ACTIVE_STATUSES:
            result[kind]["active"] += 1
    return result


def _legacy_from_events(events: List[Dict[str, Any]]) -> Dict[str, int]:
    counts = {"submitted": 0, "completed": 0, "failed": 0}
    for ev in events:
        if (ev.get("kind") or "").lower() != "legacy":
            continue
        name = (ev.get("event") or "").lower()
        if name == "job.submitted":
            counts["submitted"] += 1
        elif name == "job.completed":
            counts["completed"] += 1
        elif name == "job.failed":
            counts["failed"] += 1
    return counts


def _page_view_stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_route: Dict[str, int] = defaultdict(int)
    by_day: Dict[str, int] = defaultdict(int)
    for row in rows:
        route = (row.get("route") or row.get("path") or "unknown").strip() or "unknown"
        by_route[route] += 1
        ts = _parse_iso(row.get("ts"))
        day = ts.strftime("%Y-%m-%d") if ts else "unknown"
        by_day[day] += 1
    return {
        "total": len(rows),
        "by_route": dict(sorted(by_route.items(), key=lambda x: (-x[1], x[0]))),
        "by_day": dict(sorted(by_day.items())),
    }


def _median_seconds(values: List[float]) -> Optional[float]:
    if not values:
        return None
    s = sorted(values)
    n = len(s)
    mid = n // 2
    if n % 2:
        return round(s[mid], 1)
    return round((s[mid - 1] + s[mid]) / 2.0, 1)


def aggregate_metrics(data_root: str) -> Dict[str, Any]:
    jobs = scan_custom_jobs(data_root)
    events = _read_jsonl(events_path(data_root))
    page_views = _read_jsonl(page_views_path(data_root))

    custom = _job_bucket_counts(jobs)
    legacy = _legacy_from_events(events)

    durations: Dict[str, List[float]] = {"rhapsody": [], "diamond": []}
    for data in jobs:
        kind = infer_job_kind(data)
        if kind not in durations:
            continue
        st = (data.get("status") or "").strip().lower()
        if st not in TERMINAL_STATUSES:
            continue
        sec = _duration_seconds(data.get("created_at"), data.get("completed_at"))
        if sec is not None:
            durations[kind].append(sec)

    generated_at = datetime.now(timezone.utc).isoformat()
    return {
        "generated_at": generated_at,
        "data_root": os.path.abspath(data_root),
        "custom_jobs": {
            "rhapsody": {
                **custom["rhapsody"],
                "median_duration_sec": _median_seconds(durations["rhapsody"]),
            },
            "diamond": {
                **custom["diamond"],
                "median_duration_sec": _median_seconds(durations["diamond"]),
            },
        },
        "legacy_jobs": legacy,
        "page_views": _page_view_stats(page_views),
        "totals": {
            "custom_jobs": custom["rhapsody"]["total"] + custom["diamond"]["total"],
            "legacy_submitted": legacy["submitted"],
            "page_views": len(page_views),
        },
    }


def write_summary(data_root: str, summary: Optional[Dict[str, Any]] = None) -> str:
    summary = summary or aggregate_metrics(data_root)
    path = summary_path(data_root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    return path


def format_report(summary: Dict[str, Any]) -> str:
    lines = [
        f"Metrics summary (generated {summary.get('generated_at', '?')})",
        f"Data root: {summary.get('data_root', '?')}",
        "",
        "Custom jobs (from status.json):",
    ]
    for kind in ("rhapsody", "diamond"):
        b = summary.get("custom_jobs", {}).get(kind, {})
        med = b.get("median_duration_sec")
        med_s = f"{med}s" if med is not None else "n/a"
        lines.append(
            f"  {kind:8}  total={b.get('total', 0):4}  completed={b.get('completed', 0):4}  "
            f"failed={b.get('failed', 0):4}  active={b.get('active', 0):4}  median_duration={med_s}"
        )
    leg = summary.get("legacy_jobs", {})
    lines.extend([
        "",
        "Legacy jobs (from metrics/events.jsonl):",
        f"  submitted={leg.get('submitted', 0)}  completed={leg.get('completed', 0)}  failed={leg.get('failed', 0)}",
        "",
        "Page views (from metrics/page_views.jsonl):",
        f"  total={summary.get('page_views', {}).get('total', 0)}",
    ])
    pv = summary.get("page_views", {}).get("by_route") or {}
    if pv:
        lines.append("  by route:")
        for route, n in list(pv.items())[:12]:
            lines.append(f"    {route}: {n}")
    tot = summary.get("totals", {})
    lines.extend([
        "",
        "Totals:",
        f"  custom_jobs={tot.get('custom_jobs', 0)}  legacy_submitted={tot.get('legacy_submitted', 0)}  page_views={tot.get('page_views', 0)}",
    ])
    return "\n".join(lines)
