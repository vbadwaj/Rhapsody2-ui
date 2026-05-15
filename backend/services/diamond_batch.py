"""
Diamond batching service.

When a custom-PDB (Diamond) job is submitted we:
  1) Run ``prepare_query_for_batch`` synchronously so the per-job FASTA exists
     on disk and the job dirs are populated.
  2) Push a JSON record onto a Redis list (``DIAMOND_BATCH_REDIS_KEY``).
  3) Mark the job ``queued_for_batch`` and stamp ``next_dispatch_at`` in
     status.json so the UI can show a countdown.

Celery Beat periodically calls ``dispatch_batch()`` (default: minute 0 every
hour). The dispatcher drains the Redis list atomically, concatenates all
FASTAs, runs Diamond **once**, then enqueues one ``run_rhapsody_from_seqmsa``
Celery task per job.

Old batch staging directories are cleaned up by ``cleanup_old_batches()``
(default TTL 72h).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import redis

from config import config
from logging_config import get_logger
from services.diamond_pipeline import (
    fasta_record_id_for_job,
    prepare_query_for_batch,
    run_rhapsody_for_job,
)
from services.job_storage import job_storage

logger = get_logger(__name__)


# ── Redis helpers ────────────────────────────────────────────────────────────


def _redis_client() -> redis.Redis:
    """One client per process; URL comes from REDIS_URL."""
    return redis.Redis.from_url(config.REDIS_URL, decode_responses=True)


def _staging_root() -> str:
    """Directory holding per-batch staging artifacts (merged FASTA, XML, seqmsa)."""
    base = (config.DIAMOND_BATCH_STAGING_DIR or "").strip()
    if not base:
        base = os.path.join(config.DATA_ROOT, "batches")
    os.makedirs(base, exist_ok=True)
    return base


def _next_cron_minute_zero(now: Optional[datetime] = None) -> datetime:
    """Return the next minute-0 boundary in UTC (matches DIAMOND_BATCH_CRON default)."""
    now = now or datetime.now(timezone.utc)
    if now.minute == 0 and now.second == 0 and now.microsecond == 0:
        return now + timedelta(hours=1)
    nxt = (now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
    return nxt


# ── Public API: enqueue ──────────────────────────────────────────────────────


def enqueue_for_batch(
    job_id: str,
    uploaded_pdb_path: str,
    *,
    email: Optional[str] = None,
    start: Optional[int] = None,
    end: Optional[int] = None,
    chain: str = "A",
    uploaded_pdb_filename: Optional[str] = None,
) -> dict:
    """
    Called from the API at submission time. Prepares the per-job FASTA on
    disk, then pushes a job record onto the Redis batch list.

    Returns: ``{ "next_dispatch_at": "<isoformat>", "fasta_record_id": "...", ... }``
    """
    prep = prepare_query_for_batch(
        job_id=job_id,
        uploaded_pdb_path=uploaded_pdb_path,
        chain=chain,
        uploaded_pdb_filename=uploaded_pdb_filename,
    )

    record = {
        "schema": 1,
        "job_id": job_id,
        "fasta_record_id": prep["fasta_record_id"],
        "pdb_stem": prep["pdb_stem"],
        "chain": prep["chain"],
        "email": email,
        "start": start,
        "end": end,
        "job_root": prep["job_root"],
        "work_dir": prep["work_dir"],
        "outputs_dir": prep["outputs_dir"],
        "working_pdb_path": prep["working_pdb_path"],
        "query_fasta_path": prep["query_fasta_path"],
        "queued_at": datetime.now(timezone.utc).isoformat(),
    }

    client = _redis_client()
    client.rpush(config.DIAMOND_BATCH_REDIS_KEY, json.dumps(record))

    next_at = _next_cron_minute_zero()
    next_at_iso = next_at.isoformat()
    job_storage.set_batch_eta(job_id, next_at_iso)
    job_storage.update_job_status(
        job_id,
        "queued_for_batch",
        "Queued for the next hourly Diamond batch.",
    )
    job_storage.append_log(
        job_id,
        f"Job placed in Diamond batch queue (next dispatch ≈ {next_at_iso}).",
    )
    return {
        "next_dispatch_at": next_at_iso,
        "fasta_record_id": prep["fasta_record_id"],
        "pdb_stem": prep["pdb_stem"],
    }


# ── Public API: dispatch (called by Celery Beat) ─────────────────────────────


def _drain_pending() -> List[dict]:
    """Atomically pop all pending records from the Redis list."""
    client = _redis_client()
    key = config.DIAMOND_BATCH_REDIS_KEY
    pipe = client.pipeline()
    pipe.lrange(key, 0, -1)
    pipe.delete(key)
    raw_list, _ = pipe.execute()
    records: List[dict] = []
    for raw in raw_list or []:
        try:
            records.append(json.loads(raw))
        except Exception as e:  # noqa: BLE001
            logger.exception("Skipping malformed batch record: %s (%r)", e, raw[:160] if raw else raw)
    return records


def _validate_diamond_config() -> None:
    """Verify Diamond binaries / DB / scripts before launching."""
    required = {
        "DIAMOND_BIN": config.DIAMOND_BIN,
        "DIAMOND_DB": config.DIAMOND_DB,
        "DIAMOND_TO_SEQMSA_SCRIPT": config.DIAMOND_TO_SEQMSA_SCRIPT,
    }
    missing = [k for k, v in required.items() if not (v and str(v).strip())]
    if missing:
        raise RuntimeError(
            "Diamond batch is not configured. Set in env: " + ", ".join(missing)
        )
    for name, path in (
        ("DIAMOND_DB", config.DIAMOND_DB),
        ("DIAMOND_TO_SEQMSA_SCRIPT", config.DIAMOND_TO_SEQMSA_SCRIPT),
    ):
        if not path or not os.path.exists(path):
            raise FileNotFoundError(f"Diamond batch path missing: {name}={path}")


def dispatch_batch() -> dict:
    """
    Drain the Redis pending list, run one Diamond BLAST over the merged FASTA,
    then enqueue per-job Rhapsody tasks. Safe to call when the queue is empty
    (just returns).
    """
    records = _drain_pending()
    if not records:
        logger.info("Diamond batch dispatch: no pending records.")
        return {"batch_id": None, "queued": 0, "rhapsody_enqueued": 0}

    _validate_diamond_config()

    batch_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    staging_dir = os.path.join(_staging_root(), batch_id)
    os.makedirs(staging_dir, exist_ok=True)
    merged_fasta = os.path.join(staging_dir, "merged.fasta")
    seqmsa_outdir = os.path.join(staging_dir, "seqmsa")
    xml_path = os.path.join(staging_dir, "diamond_results.xml.gz")
    batch_log_path = os.path.join(staging_dir, "batch.log")

    def _blog(msg: str) -> None:
        line = f"[{datetime.now(timezone.utc).isoformat()}] {msg}"
        logger.info(line)
        try:
            with open(batch_log_path, "a") as f:
                f.write(line + "\n")
        except Exception:
            pass

    _blog(f"Batch {batch_id} starting with {len(records)} job(s).")

    valid_records: List[dict] = []
    with open(merged_fasta, "w") as merged:
        for rec in records:
            jid = rec["job_id"]
            qf = rec.get("query_fasta_path")
            if not qf or not os.path.isfile(qf):
                msg = f"Skipping job {jid}: query FASTA missing ({qf})."
                _blog(msg)
                job_storage.append_log(jid, msg)
                job_storage.update_job_status(
                    jid, "failed",
                    "Diamond batch could not include this job (query FASTA missing).",
                    error_details="query FASTA missing at dispatch time",
                )
                continue
            try:
                with open(qf, "r") as src:
                    merged.write(src.read().rstrip() + "\n")
                valid_records.append(rec)
                job_storage.update_job_status(
                    jid, "processing",
                    f"Diamond batch {batch_id} running ({len(records)} queries).",
                )
                job_storage.append_log(jid, f"Included in Diamond batch {batch_id}.")
            except Exception as e:  # noqa: BLE001
                msg = f"Skipping job {jid}: failed to read FASTA ({e})."
                _blog(msg)
                job_storage.append_log(jid, msg)
                job_storage.update_job_status(jid, "failed", "Failed to assemble query FASTA.", str(e))

    if not valid_records:
        _blog("No valid records to dispatch; aborting batch.")
        return {"batch_id": batch_id, "queued": 0, "rhapsody_enqueued": 0}

    _blog(f"Running Diamond once over {len(valid_records)} FASTA record(s)…")
    cmd = [
        "python", config.DIAMOND_TO_SEQMSA_SCRIPT,
        "--fasta", merged_fasta,
        "--db", config.DIAMOND_DB,
        "--outdir", seqmsa_outdir,
        "--diamond", config.DIAMOND_BIN,
        "--threads", str(config.DIAMOND_THREADS),
        "--outxml", xml_path,
    ]
    started = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=staging_dir)
    elapsed = time.time() - started
    if proc.stdout:
        for line in proc.stdout.strip().splitlines():
            _blog(f"  [diamond] {line}")
    if proc.stderr:
        for line in proc.stderr.strip().splitlines():
            _blog(f"  [diamond stderr] {line}")

    if proc.returncode != 0:
        msg = f"Diamond batch {batch_id} FAILED (rc={proc.returncode}) after {elapsed:.1f}s"
        _blog(msg)
        for rec in valid_records:
            jid = rec["job_id"]
            job_storage.append_log(jid, msg)
            job_storage.update_job_status(
                jid, "failed",
                "Shared Diamond BLAST failed. Try resubmitting.",
                error_details=(proc.stderr or proc.stdout or "")[:1000],
            )
        return {"batch_id": batch_id, "queued": len(valid_records), "rhapsody_enqueued": 0, "diamond_rc": proc.returncode}

    _blog(f"Diamond complete in {elapsed:.1f}s. Routing seqmsas…")

    # Import here to keep this module importable from non-Celery contexts (tests, CLI).
    from tasks import run_rhapsody_from_seqmsa

    enqueued = 0
    for rec in valid_records:
        jid = rec["job_id"]
        record_id = rec["fasta_record_id"]
        expected = os.path.join(seqmsa_outdir, f"{record_id}.seqmsa")
        if not os.path.isfile(expected):
            # No hits → Diamond produced no seqmsa for this query.
            msg = (f"No Diamond hits for job {jid} (expected {record_id}.seqmsa). "
                   "Marking failed: no homologues found.")
            _blog(msg)
            job_storage.append_log(jid, msg)
            job_storage.update_job_status(
                jid, "failed",
                "Diamond returned no homologues for this sequence. "
                "Rhapsody-2 requires a multiple sequence alignment.",
                error_details="no_diamond_hits",
            )
            continue

        # Move the seqmsa from staging into the job's work_dir for traceability.
        job_seqmsa = os.path.join(rec["work_dir"], f"{record_id}.seqmsa")
        try:
            shutil.copy2(expected, job_seqmsa)
        except Exception as e:  # noqa: BLE001
            msg = f"Failed to copy seqmsa for {jid}: {e}"
            _blog(msg)
            job_storage.append_log(jid, msg)
            job_storage.update_job_status(jid, "failed", "Failed to route seqmsa from batch.", str(e))
            continue

        job_storage.append_log(jid, f"Diamond batch produced seqmsa: {record_id}.seqmsa")
        job_storage.update_job_status(
            jid, "processing",
            "Diamond complete. Queued for Rhapsody-2.",
        )
        run_rhapsody_from_seqmsa.delay(
            jid,
            rec["pdb_stem"],
            rec["working_pdb_path"],
            job_seqmsa,
            rec["chain"],
            rec["outputs_dir"],
            rec["job_root"],
        )
        enqueued += 1

    _blog(f"Batch {batch_id} done: enqueued {enqueued} Rhapsody task(s).")
    return {"batch_id": batch_id, "queued": len(valid_records), "rhapsody_enqueued": enqueued}


# ── Public API: cleanup ──────────────────────────────────────────────────────


def cleanup_old_batches(ttl_hours: Optional[int] = None) -> int:
    """Delete batch staging directories older than ``ttl_hours``. Returns count removed."""
    ttl = int(ttl_hours if ttl_hours is not None else config.DIAMOND_BATCH_TTL_HOURS)
    if ttl <= 0:
        return 0
    root = _staging_root()
    cutoff = time.time() - ttl * 3600
    removed = 0
    try:
        for name in os.listdir(root):
            path = os.path.join(root, name)
            if not os.path.isdir(path):
                continue
            try:
                if os.path.getmtime(path) < cutoff:
                    shutil.rmtree(path, ignore_errors=True)
                    removed += 1
            except FileNotFoundError:
                continue
    except FileNotFoundError:
        return 0
    if removed:
        logger.info("diamond_batch cleanup: removed %d staging dir(s) older than %dh.", removed, ttl)
    return removed
