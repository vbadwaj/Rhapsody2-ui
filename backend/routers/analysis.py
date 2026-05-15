from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import FileResponse
from typing import List, Optional, Tuple
import re, time, uuid, os, tempfile, glob, subprocess, logging, asyncio, shutil, urllib.error, urllib.request
from datetime import datetime
from schemas import JobStatus, CustomJobStatus
from services.job_storage import job_storage
from services.processing import processing_service
from config import config as app_config
from services.metrics import record_event

logger = logging.getLogger(__name__)

                                                                                
                                                                 

def _submit_diamond(job_id, pdb_path, email, start, end, chain, filename):
    try:
        from tasks import run_diamond
        run_diamond.delay(job_id, pdb_path, email, start, end, chain, filename)
        logger.info(f"Diamond job {job_id} queued via Celery")
    except Exception as exc:
        logger.exception("Failed to queue Diamond job %s", job_id)
        job_storage.update_job_status(
            job_id,
            "failed",
            "Could not queue analysis — job broker unavailable.",
            error_details=str(exc),
        )
        raise HTTPException(
            status_code=503,
            detail=(
                "Analysis queue is unavailable. Ensure Redis is running and reachable "
                "(REDIS_URL), and that a Celery worker is active: "
                "celery -A tasks worker --loglevel=info"
            ),
        ) from exc


def _submit_rhapsody(job_id, pdb_path, uniprot_id, email, start, end, chain):
    try:
        from tasks import run_rhapsody
        run_rhapsody.delay(job_id, pdb_path, uniprot_id, email, start, end, chain)
        logger.info(f"Rhapsody2 job {job_id} queued via Celery")
    except Exception as exc:
        logger.exception("Failed to queue Rhapsody2 job %s", job_id)
        job_storage.update_job_status(
            job_id,
            "failed",
            "Could not queue analysis — job broker unavailable.",
            error_details=str(exc),
        )
        raise HTTPException(
            status_code=503,
            detail=(
                "Analysis queue is unavailable. Ensure Redis is running and reachable "
                "(REDIS_URL), and that a Celery worker is active: "
                "celery -A tasks worker --loglevel=info"
            ),
        ) from exc

                        
router = APIRouter()

def _outputs_dir_for_job(job_id: str):
    """Return job outputs dir from storage or from disk (for jobs that completed before backend restart)."""
    out = job_storage.get_job_outputs_dir(job_id)
    if out and os.path.isdir(out):
        return out
    disk_dir = os.path.join(app_config.DATA_ROOT, "jobs", job_id, "outputs")
    return disk_dir if os.path.isdir(disk_dir) else None


def _best_pdb_display_stem_from_output_files(
    pdb_filenames: List[str],
    deprioritize_uniprot: Optional[str] = None,
) -> Optional[str]:
    """Pick a display stem for custom jobs when several PDBs exist (upload code vs AF *_temp).

    Prefer a 4-character PDB id (e.g. 6GGE) over UniProt-like stems (e.g. P04637) and over
    derived *orinum_bfac* names.
    """
    if not pdb_filenames:
        return None
    dep = (deprioritize_uniprot or "").strip().upper() or None

    def rank(fn: str) -> Tuple[int, str]:
        stem = os.path.splitext(fn)[0]
        if stem.lower().endswith("_temp"):
            stem = stem[:-5]
        s_low = stem.lower()
        if "orinum" in s_low or "bfac" in s_low:
            return (400, stem.lower())
        u = stem.upper()
        if dep and u == dep:
            return (200, stem.lower())
        if PDB_CODE_RE.match(u):
            return (0, stem.lower())
        if UNIPROT_RE.match(u):
            return (100, stem.lower())
        return (50, stem.lower())

    best_fn = min(pdb_filenames, key=rank)
    stem = os.path.splitext(best_fn)[0]
    if stem.endswith("_temp"):
        stem = stem[:-5]
    return stem


def _find_orinum_bfac_pdb_path(outputs_dir: Optional[str]) -> Optional[str]:
    """Locate *orinum_bfac*.pdb under outputs/ or sibling code_run/ (may be nested)."""
    if not outputs_dir or not os.path.isdir(outputs_dir):
        return None
    job_root = os.path.dirname(outputs_dir)

    def scan_dir(d: str):
        if not os.path.isdir(d):
            return []
        hits = []
        hits.extend(glob.glob(os.path.join(d, "*orinum_bfac*.pdb")))
        hits.extend(glob.glob(os.path.join(d, "**", "*orinum_bfac*.pdb"), recursive=True))
        return sorted({os.path.abspath(p) for p in hits if os.path.isfile(p)})

    for d in (outputs_dir, os.path.join(job_root, "code_run")):
        found = scan_dir(d)
        if found:
            return found[0]
    return None

                
UNIPROT_RE = re.compile(r"^([OPQ]\d[A-Z0-9]{3}\d|[A-NR-Z]\d[A-Z][A-Z0-9]{2}\d(?:[A-Z0-9]{3}\d)?)$",re.IGNORECASE)
PDB_CODE_RE = re.compile(r"^[0-9][A-Z0-9]{3}$")
CHAIN_RE = re.compile(r"^[AB]$")

RCSB_PDB_DOWNLOAD = "https://files.rcsb.org/download/{}.pdb"


def _fetch_rcsb_pdb_bytes(code: str) -> bytes:
    """Synchronous download of a PDB/mmCIF-derived PDB-format file from RCSB."""
    code = code.strip().upper()
    url = RCSB_PDB_DOWNLOAD.format(code)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "RhapsodySatMutagen/1.0 (research)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise FileNotFoundError(f"PDB {code} not found at RCSB") from e
        raise RuntimeError(f"RCSB returned HTTP {e.code}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Could not reach RCSB: {e}") from e
    if not body or not body.strip():
        raise ValueError("Empty response from RCSB")
    return body


async def _download_rcsb_pdb(code: str) -> bytes:
    try:
        return await asyncio.to_thread(_fetch_rcsb_pdb_bytes, code)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except (RuntimeError, ValueError) as e:
        raise HTTPException(status_code=502, detail=str(e))

@router.post("/run")
async def run_mutagenesis(
    seq: str = Form(...),
    email: Optional[str] = Form(None),
    usePdb: Optional[str] = Form(None),     
    pdbCode: Optional[str] = Form(None),
    chain: Optional[str] = Form(None),
    pdbFile: Optional[UploadFile] = File(None),
):
    seq = seq.strip().upper()
    email = (email or "").strip() or None
    if not UNIPROT_RE.match(seq):
        raise HTTPException(status_code=400, detail="Invalid UniProt accession.")

    if usePdb is not None:
        if usePdb == "code":
            if not pdbCode or not PDB_CODE_RE.match(pdbCode.strip().upper()):
                raise HTTPException(status_code=400, detail="Invalid PDB code.")
            if not chain or not CHAIN_RE.match(chain.strip().upper()):
                raise HTTPException(status_code=400, detail="Invalid chain (A or B).")
        elif usePdb == "file":
            if not pdbFile:
                raise HTTPException(status_code=400, detail="PDB file is required when usePdb='file'.")
                                                      
            _ = await pdbFile.read(1000)
        else:
            raise HTTPException(status_code=400, detail="usePdb must be 'code' or 'file'.")

    job_id = str(uuid.uuid4())
    time.sleep(0.3)

    preview = {
        "seq": seq,
        "email": email,
        "pdbSource": usePdb or "default",
        "pdbCode": (pdbCode or "").upper() or None,
        "chain": (chain or "").upper() or None,
        "note": "Demo preview. Replace with real computation output.",
    }
    try:
        record_event(
            app_config.DATA_ROOT,
            "job.submitted",
            kind="legacy",
            job_id=job_id,
            extra={"uniprot_id": seq},
        )
    except Exception:
        logger.debug("Failed to record legacy job metric", exc_info=True)
    return JobStatus(job_id=job_id, status="done", message="Job completed (demo).", preview=preview)

@router.get("/jobs/{job_id}")
def get_job(job_id: str):
                                                   
    return JobStatus(job_id=job_id, status="done", message="Finished (demo).",
                     preview={"note": "Replace with real status lookup."})

@router.post("/upload-custom-pdb")
async def upload_custom_pdb(
    request: Request,
    pdbFile: Optional[UploadFile] = File(None),
    pdbCode: Optional[str] = Form(None),
    uniprotId: Optional[str] = Form(None),
    email: Optional[str] = Form(None),
    start: Optional[int] = Form(None),
    end: Optional[int] = Form(None),
    chain: Optional[str] = Form(None)
):
    """Upload a PDB file or fetch one by 4-character RCSB ID (files.rcsb.org), then run the same pipeline."""
    try:
        email = (email or "").strip() or None
                                                                                                         
        uniprot_id = None
        if uniprotId and uniprotId.strip():
            uniprot_id = uniprotId.strip().upper()
            if not UNIPROT_RE.match(uniprot_id):
                raise HTTPException(status_code=400, detail="Invalid UniProt ID format")

        code = (pdbCode or "").strip().upper()
        upload_fn = (pdbFile.filename or "").strip() if pdbFile else ""
        if code and upload_fn:
            raise HTTPException(status_code=400, detail="Provide either a PDB file upload or a PDB ID, not both.")
        if not code and not upload_fn:
            raise HTTPException(
                status_code=400,
                detail="Provide a PDB file (.pdb) or a 4-character PDB ID to download from RCSB (e.g. 8FE5).",
            )

        if code:
            if not PDB_CODE_RE.match(code):
                raise HTTPException(status_code=400, detail="Invalid PDB ID (expected 4 characters, e.g. 8FE5).")
            content = await _download_rcsb_pdb(code)
            uploaded_filename = f"{code}.pdb"
        else:
            if not upload_fn.lower().endswith(".pdb"):
                raise HTTPException(status_code=400, detail="File must be a PDB file (.pdb extension)")
            content = await pdbFile.read()
            if not content:
                raise HTTPException(status_code=400, detail="Empty PDB upload")
            uploaded_filename = upload_fn or "upload.pdb"
        
                                                                                          
        rng = None
        if start is not None and end is not None:
            try:
                s = int(start)
                e = int(end)
                if e < s:
                    s, e = e, s
                if (e - s + 1) < 5:
                    raise HTTPException(status_code=400, detail="Selected range must be at least 5 residues")
                if (e - s + 1) > 1400:
                    raise HTTPException(status_code=400, detail="Selected range cannot exceed 1400 residues")
                rng = (s, e)
            except ValueError:
                raise HTTPException(status_code=400, detail="start and end must be integers")

                                                       
        with tempfile.NamedTemporaryFile(delete=False, suffix='.pdb') as temp_file:
            temp_file.write(content)
            uploaded_pdb_path = temp_file.name
        
                                                         
        detected_chain = chain.strip() if chain else None
        if not detected_chain:
            chains = processing_service.parse_pdb_chains(uploaded_pdb_path)
            if chains:
                detected_chain = chains[0]                            
            else:
                detected_chain = 'A'                    

                                                                     
        requester_ip = _extract_requester_ip(request)
        job_kind = "diamond" if uniprot_id is None else "rhapsody"
        active_count = job_storage.count_active_jobs_for_requester(requester_ip, job_kind)
        if job_kind == "diamond":
            limit = max(0, int(getattr(app_config, "MAX_DIAMOND_ACTIVE_PER_IP", 2)))
        else:
            limit = max(0, int(getattr(app_config, "MAX_RHAPSODY_ACTIVE_PER_IP", 3)))
        if active_count >= limit:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Queue limit reached for your IP ({requester_ip}): "
                    f"max {limit} active {job_kind} jobs. Please wait for one to finish."
                ),
            )

                                                                                    
        job_id = job_storage.create_job(
            uniprot_id,
            email,
            chain=detected_chain,
            requester_ip=requester_ip,
            job_kind=job_kind,
        )
                                                                                     
        pdb_display_stem = os.path.splitext(os.path.basename(uploaded_filename))[0]
        if pdb_display_stem:
            job_storage.update_job_pdb_id(job_id, pdb_display_stem)
        try:
            record_event(
                app_config.DATA_ROOT,
                "job.submitted",
                kind=job_kind,
                job_id=job_id,
                extra={
                    "uniprot_id": uniprot_id,
                    "pdb_id": pdb_display_stem or None,
                },
            )
        except Exception:
            logger.debug("Failed to record custom job metric", exc_info=True)

                                                                                              
        next_dispatch_at = None
        status_str = "processing"
        if uniprot_id is None:
                                                                                                        
            start_arg = rng[0] if rng is not None else None
            end_arg = rng[1] if rng is not None else None
            _submit_diamond(job_id, uploaded_pdb_path, email or "", start_arg, end_arg, detected_chain, uploaded_filename)
            status_str = "queued_for_batch"
            try:
                from services.diamond_batch import _next_cron_minute_zero
                next_dispatch_at = _next_cron_minute_zero().isoformat()
            except Exception:
                next_dispatch_at = None
        else:
            start_arg = rng[0] if rng is not None else None
            end_arg   = rng[1] if rng is not None else None
            _submit_rhapsody(job_id, uploaded_pdb_path, uniprot_id, email or "", start_arg, end_arg, detected_chain)

        return {
            "job_id": job_id,
            "status": status_str,
            "message": (
                "Your job was queued for the next Diamond batch run (hourly)."
                if status_str == "queued_for_batch"
                else "Your custom PDB analysis has been started. Check the job status to see when it's ready."
            ),
            "uniprot_id": uniprot_id,
            "email": email,
            "next_dispatch_at": next_dispatch_at,
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to start analysis: {str(e)}")


def _extract_requester_ip(request: Request) -> str:
    """
    Best-effort requester identifier for queue limits.
    Prefer first X-Forwarded-For hop (when behind trusted proxy), fallback to request.client.host.
    """
    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"

@router.get("/custom-jobs/{job_id}")
def get_custom_job_status(job_id: str):
    """Get status of custom PDB processing job. If job is not in memory (e.g. after restart), resolve from disk when outputs exist."""
    job = job_storage.get_job(job_id)
    if job:
                                                                                        
        if getattr(job, "chain", None) is None or job.chain == "":
            chain_from_log = job_storage.get_chain_from_disk_log(job_id)
            if chain_from_log is not None:
                job.chain = chain_from_log
        if not job.pdb_id:
            outputs_dir = _outputs_dir_for_job(job_id)
            if outputs_dir:
                pdbs = sorted(
                    f for f in (os.listdir(outputs_dir) or [])
                    if f.lower().endswith(".pdb")
                )
                if pdbs:
                    stem = _best_pdb_display_stem_from_output_files(
                        pdbs,
                        deprioritize_uniprot=getattr(job, "uniprot_id", None),
                    )
                    if stem:
                        job_storage.update_job_pdb_id(job_id, stem)
        return job
    outputs_dir = _outputs_dir_for_job(job_id)
    if outputs_dir and os.path.isfile(os.path.join(outputs_dir, "predictions.txt")):
                                                                       
        pdbs = sorted(
            f for f in (os.listdir(outputs_dir) or [])
            if f.lower().endswith(".pdb")
        )
        disk_uniprot = job_storage.get_uniprot_id_from_disk_status(job_id)
        pdb_id = _best_pdb_display_stem_from_output_files(pdbs, deprioritize_uniprot=disk_uniprot)
        chain = job_storage.get_chain_from_disk_log(job_id)
        return {"job_id": job_id, "status": "completed", "message": "Results available.", "uniprot_id": disk_uniprot, "pdb_id": pdb_id, "chain": chain}
    if job_storage.has_log_file(job_id):
        raise HTTPException(status_code=404, detail="Job not found or not yet completed")
    raise HTTPException(status_code=404, detail="Job not found")

@router.get("/custom-jobs/{job_id}/chain")
def get_custom_job_chain(job_id: str):
    """Get the chain ID used for this job (from job record or parsed from job.log)."""
    job = job_storage.get_job(job_id)
    if job and getattr(job, "chain", None):
        return {"chain": (job.chain or "").strip() or None}
    chain = job_storage.get_chain_from_disk_log(job_id)
    return {"chain": chain}

@router.get("/custom-jobs/{job_id}/predictions")
def get_custom_predictions(job_id: str):
    """Get predictions.txt for completed custom job (from memory or disk)."""
    outputs_dir = _outputs_dir_for_job(job_id)
    if not outputs_dir:
        raise HTTPException(status_code=404, detail="Outputs not found for job")
    predictions_file = os.path.join(outputs_dir, "predictions.txt")
    if not os.path.isfile(predictions_file):
        raise HTTPException(status_code=404, detail="Predictions file not found")
    return FileResponse(predictions_file, media_type="text/plain")

@router.get("/custom-jobs/{job_id}/pdb-orinum-bfac")
def get_custom_orinum_bfac_pdb(job_id: str):
    """Return the B-factor–annotated PDB (*orinum_bfac*.pdb) for export / download."""
    outputs_dir = _outputs_dir_for_job(job_id)
    path = _find_orinum_bfac_pdb_path(outputs_dir)
    if not path:
        raise HTTPException(
            status_code=404,
            detail="orinum_bfac PDB not found for this job (still processing or pipeline did not emit it).",
        )
    return FileResponse(
        path,
        media_type="chemical/x-pdb",
        filename=os.path.basename(path),
    )


@router.get("/custom-jobs/{job_id}/pdb")
def get_custom_pdb(job_id: str):
    """Get PDB file for completed custom job, preferring *orinum_bfac*.pdb."""
    outputs_dir = _outputs_dir_for_job(job_id)
    if not outputs_dir:
        raise HTTPException(status_code=404, detail="Outputs not found for job")

    bfac_path = _find_orinum_bfac_pdb_path(outputs_dir)
    if bfac_path:
        return FileResponse(
            bfac_path,
            media_type="chemical/x-pdb",
            filename=os.path.basename(bfac_path),
        )

    job = job_storage.get_job(job_id)
    if job and job.uniprot_id:
        fallback_pdb = os.path.join(outputs_dir, f"{job.uniprot_id}_temp.pdb")
    else:
        fallback_pdb = os.path.join(outputs_dir, "query_temp.pdb")
        if not os.path.isfile(fallback_pdb):
            pdbs = sorted(glob.glob(os.path.join(outputs_dir, "*.pdb")))
            fallback_pdb = pdbs[0] if pdbs else ""
    if not fallback_pdb or not os.path.isfile(fallback_pdb):
        raise HTTPException(status_code=404, detail="PDB file not found")
    return FileResponse(
        fallback_pdb,
        media_type="chemical/x-pdb",
        filename=os.path.basename(fallback_pdb),
    )

@router.get("/custom-jobs/{job_id}/heatmaps")
def list_custom_job_heatmaps(job_id: str):
    """List heatmap PNG filenames in job outputs (heatmap_*.png)."""
    outputs_dir = _outputs_dir_for_job(job_id)
    if not outputs_dir:
        raise HTTPException(status_code=404, detail="Outputs not found for job")
    files = sorted(f for f in os.listdir(outputs_dir) if f.startswith("heatmap_") and f.endswith(".png"))
    return {"files": files}

@router.get("/custom-jobs/{job_id}/heatmaps/{filename:path}")
def get_custom_job_heatmap(job_id: str, filename: str):
    """Serve a heatmap image from job outputs. Filename must be heatmap_*.png."""
    if not filename.startswith("heatmap_") or not filename.endswith(".png"):
        raise HTTPException(status_code=400, detail="Invalid heatmap filename")
    outputs_dir = _outputs_dir_for_job(job_id)
    if not outputs_dir:
        raise HTTPException(status_code=404, detail="Outputs not found for job")
    path = os.path.join(outputs_dir, filename)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Heatmap file not found")
    return FileResponse(path, media_type="image/png")

@router.get("/custom-jobs/{job_id}/logs")
def get_custom_job_logs(job_id: str, offset: int = 0):
    """Stream job logs incrementally using offset. Logs are persisted to disk so they remain available after the job ends and after backend restart."""
    if not job_storage.job_exists(job_id) and not job_storage.has_log_file(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    lines, next_offset = job_storage.read_logs(job_id, offset)
    return {"lines": lines, "nextOffset": next_offset}

_ALLOWED_STRUCTURE_EXTENSIONS = (".pdb", ".ent", ".cif", ".mmcif")

                                                                                    
_DIAMOND_CHAIN_FILTER_MIN_PIDENT = float(os.getenv("DIAMOND_CHAIN_FILTER_MIN_PIDENT", "35"))
_DIAMOND_CHAIN_FILTER_MIN_ALN_LEN = int(os.getenv("DIAMOND_CHAIN_FILTER_MIN_ALN_LEN", "30"))

                                                                                            
                                                                                                         
_AF_CHAIN_FILTER_MIN_PIDENT = float(os.getenv("AF_CHAIN_FILTER_MIN_PIDENT", "90"))
_AF_CHAIN_FILTER_MIN_ALN_LEN = int(os.getenv("AF_CHAIN_FILTER_MIN_ALN_LEN", "30"))


def _needleman_wunsch_pair(seq1: str, seq2: str) -> Tuple[List[str], List[str]]:
    """Global NW (same scoring as pdb_subset scripts). Returns gapped alignments as char lists."""
    match, mismatch, gap = 2, -2, -10
    len1, len2 = len(seq1), len(seq2)
    dp = [[0] * (len2 + 1) for _ in range(len1 + 1)]
    bt = [[None] * (len2 + 1) for _ in range(len1 + 1)]
    for i in range(1, len1 + 1):
        dp[i][0] = dp[i - 1][0] + gap
        bt[i][0] = "U"
    for j in range(1, len2 + 1):
        dp[0][j] = dp[0][j - 1] + gap
        bt[0][j] = "L"
    for i in range(1, len1 + 1):
        for j in range(1, len2 + 1):
            score_diag = dp[i - 1][j - 1] + (match if seq1[i - 1] == seq2[j - 1] else mismatch)
            score_up = dp[i - 1][j] + gap
            score_left = dp[i][j - 1] + gap
            max_score = max(score_diag, score_up, score_left)
            if score_diag == max_score:
                bt[i][j] = "D"
            elif score_up == max_score:
                bt[i][j] = "U"
            else:
                bt[i][j] = "L"
            dp[i][j] = max_score
    aligned1: List[str] = []
    aligned2: List[str] = []
    i, j = len1, len2
    while i > 0 or j > 0:
        if bt[i][j] == "D":
            aligned1.append(seq1[i - 1])
            aligned2.append(seq2[j - 1])
            i -= 1
            j -= 1
        elif bt[i][j] == "U":
            aligned1.append(seq1[i - 1])
            aligned2.append("-")
            i -= 1
        elif bt[i][j] == "L":
            aligned1.append("-")
            aligned2.append(seq2[j - 1])
            j -= 1
        else:
            break
    aligned1.reverse()
    aligned2.reverse()
    return aligned1, aligned2


def _nw_identity_from_aligned(aligned1: List[str], aligned2: List[str]) -> Tuple[int, int, float]:
    """Count columns with both residues (non-gap), identical pairs, and percent identity over those columns."""
    n_aln = 0
    n_id = 0
    for a, b in zip(aligned1, aligned2):
        if a != "-" and b != "-":
            n_aln += 1
            if a == b:
                n_id += 1
    pident = (100.0 * n_id / n_aln) if n_aln else 0.0
    return n_aln, n_id, pident


def _af_f1_primary_chain_sequence(pdb_path: str, ps) -> Tuple[Optional[str], Optional[str]]:
    """CA sequence and chain id used (prefer A, else sole chain, else first sorted) for an AlphaFold PDB."""
    chains = ps.parse_pdb_chains(pdb_path)
    if not chains:
        return None, None
    if len(chains) == 1:
        c = chains[0]
    elif "A" in chains:
        c = "A"
    else:
        c = sorted(chains, key=lambda x: (x != " ", x))[0]
    seq = _pdb_to_fasta_inline(pdb_path, c)
    if len(seq) < 10:
        return None, c
    return seq, c


def _uniprot_accession_match(hit_id: str, target: str) -> bool:
    """True if Diamond subject ID refers to the same UniProt as target (isoform-tolerant)."""
    h = (hit_id or "").strip().upper()
    t = (target or "").strip().upper()
    if not h or not t:
        return False
    if h == t:
        return True
    h_base = h.split("-")[0]
    t_base = t.split("-")[0]
    return h_base == t_base


def _realign_for_display(q_raw: str, s_raw: str) -> tuple[str, str]:
    """Re-align two ungapped sequences using LCS so gaps appear at the correct insertion points."""
    from difflib import SequenceMatcher
    matcher = SequenceMatcher(None, q_raw, s_raw, autojunk=False)
    q_parts: list[str] = []
    s_parts: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            q_parts.append(q_raw[i1:i2])
            s_parts.append(s_raw[j1:j2])
        elif tag == "replace":
            qlen, slen = i2 - i1, j2 - j1
            if qlen <= slen:
                q_parts.append(q_raw[i1:i2] + "-" * (slen - qlen))
                s_parts.append(s_raw[j1:j2])
            else:
                q_parts.append(q_raw[i1:i2])
                s_parts.append(s_raw[j1:j2] + "-" * (qlen - slen))
        elif tag == "insert":
            q_parts.append("-" * (j2 - j1))
            s_parts.append(s_raw[j1:j2])
        elif tag == "delete":
            q_parts.append(q_raw[i1:i2])
            s_parts.append("-" * (i2 - i1))
    return "".join(q_parts), "".join(s_parts)


def _diamond_blastp_sequence_hits(
    seq: str,
    tmp_dir: str,
    query_stem: str,
    local_db: str,
    diamond_bin: str,
    max_targets: int = 5,
):
    """
    Run diamond blastp for one protein sequence (same settings as /api/suggest-uniprot).
    Returns (list of hit dicts, error_string_or_None).
    """
    if len(seq) < 10:
        return [], "sequence_too_short"
    safe_stem = re.sub(r"[^A-Za-z0-9_.-]", "_", query_stem)[:80] or "query"
    query_fasta = os.path.join(tmp_dir, f"{safe_stem}.fasta")
    with open(query_fasta, "w") as f:
        f.write(f">{safe_stem}\n{seq}\n")
    out_tsv = os.path.join(tmp_dir, f"{safe_stem}_hits.tsv")
    cmd = [
        diamond_bin,
        "blastp",
        "--query",
        query_fasta,
        "--db",
        local_db,
        "--out",
        out_tsv,
        "--outfmt",
        "6",
        "qseqid",
        "sseqid",
        "pident",
        "length",
        "evalue",
        "qseq",
        "sseq",
        "qstart",
        "sstart",
        "--max-target-seqs",
        str(max_targets),
        "--threads",
        "4",
        "--quiet",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=tmp_dir, timeout=60)
    if result.returncode != 0:
        err = (result.stderr or result.stdout or "")[:400]
        return [], err or "diamond_failed"

    suggestions = []
    if os.path.isfile(out_tsv):
        with open(out_tsv) as f:
            for line in f:
                parts = line.strip().split("\t")
                if len(parts) >= 3:
                    uniprot_id = parts[1]
                    pident = float(parts[2])
                    aln_len = int(parts[3]) if len(parts) >= 4 else 0
                    evalue = float(parts[4]) if len(parts) >= 5 else None
                    query_aligned_raw = parts[5] if len(parts) >= 6 else ""
                    subject_aligned_raw = parts[6] if len(parts) >= 7 else ""
                    qstart = int(parts[7]) if len(parts) >= 8 else 1
                    sstart = int(parts[8]) if len(parts) >= 9 else 1
                                                                            
                                                                        
                    q_raw = query_aligned_raw.replace("-", "")
                    s_raw = subject_aligned_raw.replace("-", "")
                    display_q, display_s = _realign_for_display(q_raw, s_raw)
                    suggestions.append(
                        {
                            "uniprot_id": uniprot_id,
                            "identity": round(pident, 1),
                            "aligned_length": aln_len,
                            "evalue": evalue,
                            "query_aligned": display_q,
                            "subject_aligned": display_s,
                            "qstart": qstart,
                            "sstart": sstart,
                        }
                    )
    return suggestions, None


@router.post("/detect-pdb-chains")
async def detect_pdb_chains(
    pdbFile: Optional[UploadFile] = File(None),
    pdbCode: Optional[str] = Form(None),
    uniprotId: Optional[str] = Form(None),
):
    """Detect chains/ranges from an uploaded structure (PDB/ENT/CIF) or from a 4-character RCSB PDB ID.

    If ``uniprotId`` is set: prefer filtering chains by global alignment to **AlphaFold F1** for that
    UniProt (primary AF chain, usually ``A``)—the same reference the Rhapsody pipeline uses. If the F1
    PDB is missing under ``PDB_LIB_DIR``, fall back to the local Diamond DB (``LOCAL_UNIPROT_DB``) if
    configured; otherwise all chains are returned with a short note.
    """
    uploaded_pdb_path = None
    try:
        code = (pdbCode or "").strip().upper()
        fn = (pdbFile.filename or "").strip().lower() if pdbFile else ""
        if code and fn:
            raise HTTPException(status_code=400, detail="Provide either a PDB file or a PDB ID, not both.")
        if not code and not fn:
            raise HTTPException(status_code=400, detail="Provide a structure file or a PDB ID (e.g. 8FE5).")

        if code:
            if not PDB_CODE_RE.match(code):
                raise HTTPException(status_code=400, detail="Invalid PDB ID (e.g. 8FE5).")
            content = await _download_rcsb_pdb(code)
            suffix = ".pdb"
        else:
            if not any(fn.endswith(ext) for ext in _ALLOWED_STRUCTURE_EXTENSIONS):
                raise HTTPException(
                    status_code=400,
                    detail=f"File must be a structure file: {', '.join(_ALLOWED_STRUCTURE_EXTENSIONS)}",
                )
            content = await pdbFile.read()
            suffix = ".pdb" if fn.endswith(".pdb") or fn.endswith(".ent") else ".cif"

        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            temp_file.write(content)
            uploaded_pdb_path = temp_file.name

        chains_with_ranges = processing_service.parse_pdb_chains_with_ranges(uploaded_pdb_path)
        chains = [c["chain"] for c in chains_with_ranges]
        ranges = {c["chain"]: {"firstResidue": c["firstResidue"], "lastResidue": c["lastResidue"]} for c in chains_with_ranges}
        payload: dict = {"chains": chains, "count": len(chains), "ranges": ranges}

        uid = (uniprotId or "").strip().upper()
        if uid:
            if not UNIPROT_RE.match(uid):
                raise HTTPException(status_code=400, detail="Invalid UniProt ID for chain filter.")

            af_pdb = os.path.join(processing_service.PDB_LIB_DIR, f"AF-{uid}-F1-model_v4.pdb")
            af_seq = None
            af_chain_ref = None
            if os.path.isfile(af_pdb):
                try:
                    af_seq, af_chain_ref = _af_f1_primary_chain_sequence(af_pdb, processing_service)
                except Exception:
                    af_seq, af_chain_ref = None, None

            if af_seq and len(af_seq) >= 10:
                kept_chains_af: list = []
                kept_ranges_af: dict = {}
                chain_af_align: dict = {}
                for c in chains_with_ranges:
                    cid = c["chain"]
                    try:
                        qseq = _pdb_to_fasta_inline(uploaded_pdb_path, cid)
                    except Exception as exc:
                        chain_af_align[cid] = {
                            "matches_af": False,
                            "aligned_length": 0,
                            "identity_pct": 0.0,
                            "identical_positions": 0,
                            "error": str(exc),
                        }
                        continue
                    if len(qseq) < 10:
                        chain_af_align[cid] = {
                            "matches_af": False,
                            "aligned_length": 0,
                            "identity_pct": 0.0,
                            "identical_positions": 0,
                            "error": "sequence_too_short",
                        }
                        continue
                    al1, al2 = _needleman_wunsch_pair(qseq, af_seq)
                    n_aln, n_id, pident = _nw_identity_from_aligned(al1, al2)
                    matched = n_aln >= _AF_CHAIN_FILTER_MIN_ALN_LEN and pident >= _AF_CHAIN_FILTER_MIN_PIDENT
                    chain_af_align[cid] = {
                        "matches_af": matched,
                        "aligned_length": n_aln,
                        "identity_pct": round(pident, 1),
                        "identical_positions": n_id,
                        "error": None,
                    }
                    if matched:
                        kept_chains_af.append(cid)
                        kept_ranges_af[cid] = ranges[cid]

                payload["chains"] = kept_chains_af
                payload["ranges"] = kept_ranges_af
                payload["count"] = len(kept_chains_af)
                payload["af_chain_filter"] = True
                payload["target_uniprot"] = uid
                payload["af_reference"] = {
                    "fragment": "F1",
                    "alphafold_chain": af_chain_ref,
                    "pdb_basename": os.path.basename(af_pdb),
                }
                payload["chain_af_align"] = chain_af_align
                payload["chain_filter_thresholds"] = {
                    "min_identity_pct": _AF_CHAIN_FILTER_MIN_PIDENT,
                    "min_aligned_length": _AF_CHAIN_FILTER_MIN_ALN_LEN,
                    "filter": "alphafold_f1_nw",
                }
                if not kept_chains_af:
                    payload["alignment_note"] = (
                        f"No chain aligned to AlphaFold {uid} (F1, chain {af_chain_ref!r}) at "
                        f"≥{_AF_CHAIN_FILTER_MIN_PIDENT:g}% identity over ≥{_AF_CHAIN_FILTER_MIN_ALN_LEN} aligned positions. "
                        "Clear UniProt to list all chains."
                    )
            else:
                local_db = (app_config.LOCAL_UNIPROT_DB or "").strip()
                diamond_bin = (app_config.DIAMOND_BIN or "diamond").strip() or "diamond"
                if not local_db or not os.path.isfile(local_db):
                    payload["diamond_chain_filter_skipped"] = True
                    payload["alignment_note"] = (
                        f"No usable AlphaFold F1 sequence for {uid} under PDB_LIB_DIR and no local Diamond DB; "
                        "showing all chains. Add AF-{UniProt}-F1-model_v4.pdb or set LOCAL_UNIPROT_DB."
                    )
                else:
                    filter_tmp = tempfile.mkdtemp(prefix="chainfilt-")
                    try:
                        chain_diamond: dict = {}
                        kept_chains: list = []
                        kept_ranges: dict = {}
                        for c in chains_with_ranges:
                            cid = c["chain"]
                            try:
                                seq = _pdb_to_fasta_inline(uploaded_pdb_path, cid)
                            except Exception as exc:
                                chain_diamond[cid] = {
                                    "matched_target_uniprot": False,
                                    "hits": [],
                                    "error": str(exc),
                                }
                                continue
                            stem = f"chain_{cid}"
                            hits, err = _diamond_blastp_sequence_hits(
                                seq, filter_tmp, stem, local_db, diamond_bin, max_targets=5
                            )
                            matched = False
                            best_hit = None
                            for h in hits:
                                if _uniprot_accession_match(h["uniprot_id"], uid):
                                    if (
                                        float(h["identity"]) >= _DIAMOND_CHAIN_FILTER_MIN_PIDENT
                                        and int(h["aligned_length"]) >= _DIAMOND_CHAIN_FILTER_MIN_ALN_LEN
                                    ):
                                        matched = True
                                        best_hit = h
                                        break
                            chain_diamond[cid] = {
                                "matched_target_uniprot": matched,
                                "hits": hits,
                                "best_matching_hit": best_hit,
                                "error": err,
                            }
                            if matched:
                                kept_chains.append(cid)
                                kept_ranges[cid] = ranges[cid]

                        payload["chains"] = kept_chains
                        payload["ranges"] = kept_ranges
                        payload["count"] = len(kept_chains)
                        payload["diamond_chain_filter"] = True
                        payload["target_uniprot"] = uid
                        payload["chain_diamond"] = chain_diamond
                        payload["chain_filter_thresholds"] = {
                            "min_identity_pct": _DIAMOND_CHAIN_FILTER_MIN_PIDENT,
                            "min_aligned_length": _DIAMOND_CHAIN_FILTER_MIN_ALN_LEN,
                            "filter": "diamond_local_db",
                        }
                        if not kept_chains:
                            payload["alignment_note"] = (
                                f"No chain matched UniProt {uid} in the local Diamond DB at "
                                f"≥{_DIAMOND_CHAIN_FILTER_MIN_PIDENT:g}% identity and ≥{_DIAMOND_CHAIN_FILTER_MIN_ALN_LEN} aligned positions. "
                                "Clear UniProt to list all chains, or check the accession."
                            )
                    finally:
                        shutil.rmtree(filter_tmp, ignore_errors=True)

        return payload

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to detect chains: {str(e)}")
    finally:
        if uploaded_pdb_path and os.path.exists(uploaded_pdb_path):
            try:
                os.remove(uploaded_pdb_path)
            except OSError:
                pass


                                                                               

def _pdb_to_fasta_inline(pdb_path: str, chain: str) -> str:
    """Extract FASTA sequence for a given chain from a PDB file (ATOM CA only, first model)."""
    aa_names = {
        'ALA': 'A', 'CYS': 'C', 'ASP': 'D', 'GLU': 'E', 'PHE': 'F', 'GLY': 'G', 'HIS': 'H',
        'ILE': 'I', 'LYS': 'K', 'LEU': 'L', 'MET': 'M', 'ASN': 'N', 'PRO': 'P', 'GLN': 'Q',
        'ARG': 'R', 'SER': 'S', 'THR': 'T', 'VAL': 'V', 'TRP': 'W', 'TYR': 'Y',
    }
    seen: set = set()
    seq = []
    in_first_model = True
    with open(pdb_path) as f:
        for line in f:
            if line.startswith("ENDMDL"):
                in_first_model = False
                continue
            if not in_first_model:
                continue
            if not line.startswith("ATOM  ") or len(line) < 27:
                continue
            if line[12:16].strip() != "CA":
                continue
                                                                       
            pdb_chain = line[21:22].strip()
            if chain and pdb_chain != chain:
                continue
            resnum = line[22:27].strip()
            resname = line[17:20].strip()
            if resnum not in seen:
                seen.add(resnum)
                seq.append(aa_names.get(resname, 'X'))
    return ''.join(seq)


@router.post("/suggest-uniprot")
async def suggest_uniprot(
    pdbFile: Optional[UploadFile] = File(None),
    pdbCode: Optional[str] = Form(None),
    chain: str = Form(default=""),
):
    """
    Given an uploaded PDB or RCSB PDB ID and a chain ID, extract the sequence and search the
    pre-built local Diamond database of existing UniProt results.
    Returns up to 5 matching UniProt IDs with identity scores.
    """
    local_db = app_config.LOCAL_UNIPROT_DB
    diamond_bin = app_config.DIAMOND_BIN

    if not local_db or not os.path.isfile(local_db):
        raise HTTPException(
            status_code=503,
            detail=(
                "Local UniProt database not built yet. "
                "Run: python backend/scripts/build_local_uniprot_db.py"
            ),
        )

    code = (pdbCode or "").strip().upper()
    fn = (pdbFile.filename or "").strip().lower() if pdbFile else ""
    if code and fn:
        raise HTTPException(status_code=400, detail="Provide either a PDB file or a PDB ID, not both.")
    if not code and not fn:
        raise HTTPException(status_code=400, detail="Provide a structure file or a PDB ID.")

    with tempfile.TemporaryDirectory() as tmpdir:
        if code:
            if not PDB_CODE_RE.match(code):
                raise HTTPException(status_code=400, detail="Invalid PDB ID.")
            data = await _download_rcsb_pdb(code)
            pdb_path = os.path.join(tmpdir, f"{code}.pdb")
            with open(pdb_path, "wb") as f:
                f.write(data)
        else:
            if not any(fn.endswith(ext) for ext in _ALLOWED_STRUCTURE_EXTENSIONS):
                raise HTTPException(status_code=400, detail="File must be a PDB/ENT/CIF structure file.")
            pdb_path = os.path.join(tmpdir, "query.pdb")
            data = await pdbFile.read()
            with open(pdb_path, "wb") as f:
                f.write(data)

                                                  
        try:
            seq = _pdb_to_fasta_inline(pdb_path, chain.strip())
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Could not extract sequence: {e}")

        if len(seq) < 10:
            raise HTTPException(
                status_code=400,
                detail=f"Extracted sequence too short ({len(seq)} residues). Check chain ID.",
            )

        suggestions, derr = _diamond_blastp_sequence_hits(seq, tmpdir, "query", local_db, diamond_bin, max_targets=5)
        if derr == "sequence_too_short":
            raise HTTPException(
                status_code=400,
                detail=f"Extracted sequence too short ({len(seq)} residues). Check chain ID.",
            )
        if derr and not suggestions:
            raise HTTPException(
                status_code=500,
                detail=f"Diamond search failed: {derr[:300]}",
            )

        return {
            "query_length": len(seq),
            "query_sequence": seq,
            "suggestions": suggestions,
        }