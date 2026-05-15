"""
Celery tasks for long-running jobs (Diamond BLAST batching and Rhapsody2).

The worker is started separately:
    celery -A tasks worker --loglevel=info

The beat scheduler (separate process) periodically fires
``tasks.diamond_batch_dispatch`` and ``tasks.diamond_batch_cleanup`` per the
cron strings configured in ``celery_app.py``.

Concurrency is controlled by DIAMOND_MAX_CONCURRENT in env / .env.
"""
import logging
import os

from celery_app import celery
from services.job_storage import job_storage

logger = logging.getLogger(__name__)


@celery.task(bind=True, name="tasks.run_rhapsody")
def run_rhapsody(
    self,
    job_id: str,
    uploaded_pdb_path: str,
    uniprot_id: str,
    email: str,
    start: int = None,
    end: int = None,
    chain: str = "A",
):
    """
    Existing UniProt-driven Rhapsody2 pipeline. Unchanged.
    """
    job_storage.update_job_status(job_id, "processing", "Rhapsody2 pipeline starting...")
    from services.processing import processing_service
    processing_service.process_custom_pdb(
        job_id=job_id,
        uploaded_pdb_path=uploaded_pdb_path,
        uniprot_id=uniprot_id,
        email=email,
        start=start,
        end=end,
        chain=chain,
    )


@celery.task(bind=True, name="tasks.run_diamond")
def run_diamond(
    self,
    job_id: str,
    uploaded_pdb_path: str,
    email: str,
    start: int = None,
    end: int = None,
    chain: str = "A",
    uploaded_pdb_filename: str = None,
):
    """
    Custom-PDB / no-UniProt path. Now batched: this task only prepares the
    per-job FASTA and pushes the job onto the Redis batch queue. Celery Beat
    dispatches the actual Diamond run periodically.
    """
    from services.diamond_batch import enqueue_for_batch
    try:
        enqueue_for_batch(
            job_id=job_id,
            uploaded_pdb_path=uploaded_pdb_path,
            email=email or None,
            start=start,
            end=end,
            chain=chain,
            uploaded_pdb_filename=uploaded_pdb_filename,
        )
    except Exception as exc:                
        logger.exception("enqueue_for_batch failed for job %s", job_id)
        job_storage.update_job_status(
            job_id, "failed",
            "Could not enqueue job for Diamond batch.",
            error_details=str(exc),
        )
        raise
    finally:
                                                                               
        try:
            if uploaded_pdb_path and os.path.exists(uploaded_pdb_path):
                os.remove(uploaded_pdb_path)
        except Exception:
            pass


@celery.task(name="tasks.diamond_batch_dispatch")
def diamond_batch_dispatch():
    """Periodic: drain pending queries, run Diamond once, fan out Rhapsody tasks."""
    from services.diamond_batch import dispatch_batch
    try:
        return dispatch_batch()
    except Exception as exc:                
        logger.exception("diamond_batch_dispatch failed: %s", exc)
        raise


@celery.task(name="tasks.diamond_batch_cleanup")
def diamond_batch_cleanup():
    """Periodic: prune batch staging dirs older than DIAMOND_BATCH_TTL_HOURS."""
    from services.diamond_batch import cleanup_old_batches
    try:
        return cleanup_old_batches()
    except Exception as exc:                
        logger.exception("diamond_batch_cleanup failed: %s", exc)
        raise


@celery.task(bind=True, name="tasks.run_rhapsody_from_seqmsa")
def run_rhapsody_from_seqmsa(
    self,
    job_id: str,
    pdb_stem: str,
    working_pdb_path: str,
    seqmsa_path: str,
    chain: str = "A",
    outputs_dir: str = None,
    job_root: str = None,
):
    """
    Post-Diamond Rhapsody2 run for a single job. Enqueued by the batch
    dispatcher once Diamond has produced this job's <UUID>.seqmsa.
    """
    from services.diamond_pipeline import run_rhapsody_for_job
    run_rhapsody_for_job(
        job_id,
        pdb_stem=pdb_stem,
        working_pdb_path=working_pdb_path,
        seqmsa_path=seqmsa_path,
        chain=chain or "A",
        outputs_dir=outputs_dir,
        job_root=job_root,
    )
