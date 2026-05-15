"""
Diamond BLAST pipeline for PDB-only submissions (no UniProt).

Split into two halves so jobs can be **batched**:

  prepare_query_for_batch(...)  — runs at submission time per job.
      Creates working PDB, extracts FASTA (one record, header = "job_<UUID>"),
      sets up job dirs.  No Diamond call.

  run_rhapsody_for_job(...)     — runs after the shared Diamond batch has
      produced this job's `<job_<UUID>>.seqmsa`.  Copies seqmsa + working PDB
      into the job's code_run/, validates lengths, runs Rhapsody-2, and copies
      outputs.

The Diamond invocation itself (one process per batch, multi-record FASTA in,
many seqmsa files out) lives in services/diamond_batch.py.
"""
import os
import sys
import shlex
import shutil
import subprocess
import traceback
import logging
from typing import Optional

from config import config
from services.job_storage import job_storage
from logging_config import get_logger, log_with_context

logger = get_logger(__name__)


def fasta_record_id_for_job(job_id: str) -> str:
    """Stable FASTA header id used to route the corresponding .seqmsa back to a job."""
    return f"job_{job_id}"


def _venv_python() -> str:
    return shlex.quote(sys.executable)


def _make_working_pdb(src_pdb_path: str, dest_pdb_path: str, chain: str) -> None:
    """Working PDB: first-model ATOM-only for the requested chain, no HETATM."""
    chain_char = (chain or " ").strip() or " "
    in_first_model = True
    with open(src_pdb_path, "r") as f_in, open(dest_pdb_path, "w") as f_out:
        for line in f_in:
            if line.startswith("ENDMDL"):
                in_first_model = False
                continue
            if not in_first_model:
                continue
            if line.startswith("ATOM  ") and len(line) > 21:
                line_chain = line[21].strip() or " "
                if line_chain == chain_char:
                    f_out.write(line)
        f_out.write("END\n")


def _count_pdb_residues(pdb_path: str) -> int:
    """Count unique residues (resseq+icode) in ATOM lines (first model). Matches ProDy CA count for single chain."""
    seen = set()
    in_first_model = True
    with open(pdb_path, "r") as f:
        for line in f:
            if line.startswith("ENDMDL"):
                in_first_model = False
                continue
            if not in_first_model or not line.startswith("ATOM  ") or len(line) < 27:
                continue
            key = (line[22:26].strip(), line[26:27].strip() or " ")
            seen.add(key)
    return len(seen)


def _get_seqmsa_width(seqmsa_path: str) -> int:
    """Return alignment width (length of first sequence line) in seqmsa file."""
    with open(seqmsa_path, "r") as f:
        for line in f:
            line = line.strip()
            if line:
                return len(line)
    return 0


def _get_fasta_query_length(fasta_path: str) -> int:
    """Return length of first sequence in FASTA (no gaps)."""
    length = 0
    with open(fasta_path, "r") as f:
        for line in f:
            line = line.strip()
            if line.startswith(">"):
                if length > 0:
                    break
                continue
            length += len(line)
    return length


def _run_and_stream_log(job_id: str, cmd, prefix_stdout: str, prefix_stderr: str, cwd=None, shell=False):
    """Run a subprocess, stream stdout/stderr to the job log. Returns (rc, stdout, stderr)."""
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1, cwd=cwd, shell=shell
    )
    stdout_lines, stderr_lines = [], []

    def read_stream(stream, prefix, acc):
        for line in iter(stream.readline, ""):
            acc.append(line)
            job_storage.append_log(job_id, prefix + line.rstrip())

    import threading
    t_out = threading.Thread(target=read_stream, args=(proc.stdout, prefix_stdout, stdout_lines))
    t_err = threading.Thread(target=read_stream, args=(proc.stderr, prefix_stderr, stderr_lines))
    t_out.start()
    t_err.start()
    proc.wait()
    t_out.join(timeout=5)
    t_err.join(timeout=5)
    return proc.returncode, "\n".join(stdout_lines), "\n".join(stderr_lines)


                                                                               


def prepare_query_for_batch(
    job_id: str,
    uploaded_pdb_path: str,
    chain: str = "A",
    uploaded_pdb_filename: Optional[str] = None,
) -> dict:
    """
    Per-job pre-processing for a batched Diamond run.

    Creates the working PDB and writes a single-record FASTA whose header is
    ``job_<UUID>`` so that the corresponding ``.seqmsa`` produced by the batch
    can be routed back to this job.

    Returns a dict with absolute paths the batch dispatcher needs:
        {
            "job_id": ...,
            "fasta_record_id": "job_<UUID>",
            "pdb_stem": <display stem from upload>,
            "chain": <effective chain>,
            "job_root": ...,
            "work_dir": ...,
            "outputs_dir": ...,
            "working_pdb_path": ...,
            "query_fasta_path": ...,
        }

    Raises on any failure. Caller is responsible for cleaning up
    ``uploaded_pdb_path`` (we intentionally don't delete it here so the same
    upload survives a process restart between enqueue and dispatch).
    """
    if not config.PDB_TO_FASTA_SCRIPT or not os.path.isfile(config.PDB_TO_FASTA_SCRIPT):
        raise FileNotFoundError(
            f"PDB_TO_FASTA_SCRIPT not configured/found: {config.PDB_TO_FASTA_SCRIPT!r}"
        )

    job_storage.append_log(job_id, "Preparing Diamond query (enqueueing for next batch dispatch)…")

    job_root = os.path.join(config.DATA_ROOT, "jobs", job_id)
    outputs_dir = os.path.join(job_root, "outputs")
    work_dir = os.path.join(job_root, "work")
    os.makedirs(outputs_dir, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)
    job_storage.set_job_outputs_dir(job_id, outputs_dir)

    chain_param = chain if chain else "A"
    if uploaded_pdb_filename and os.path.basename(uploaded_pdb_filename.strip()):
        pdb_stem = os.path.splitext(os.path.basename(uploaded_pdb_filename.strip()))[0]
    else:
        pdb_stem = os.path.splitext(os.path.basename(uploaded_pdb_path))[0]
    pdb_stem = "".join(c if c.isalnum() or c in "_-" else "_" for c in pdb_stem) or "query"
    job_storage.append_log(job_id, f"PDB display stem: {pdb_stem}")

                                                                                   
                                                                             
    job_upload_pdb = os.path.join(work_dir, "upload.pdb")
    shutil.copy2(uploaded_pdb_path, job_upload_pdb)

    working_pdb = os.path.join(work_dir, f"{pdb_stem}.pdb")
    _make_working_pdb(job_upload_pdb, working_pdb, chain_param)
    working_residues = _count_pdb_residues(working_pdb)
    if working_residues == 0:
        raise RuntimeError(
            f"Working PDB has no residues for chain {chain_param!r}. "
            "Check that the chain ID matches your structure (e.g. A, B, or space for blank)."
        )
    job_storage.append_log(
        job_id,
        f"Working PDB created: {pdb_stem}.pdb (chain {chain_param!r}, {working_residues} residues, ATOM-only, no HETATM)."
    )

                                                                                  
    record_id = fasta_record_id_for_job(job_id)
    query_fasta = os.path.join(work_dir, f"{record_id}.fasta")
    cmd_fasta = [
        "python", config.PDB_TO_FASTA_SCRIPT,
        working_pdb,
        "--chain", chain_param,
        "--name", record_id,
        "-o", query_fasta,
    ]
    result = subprocess.run(cmd_fasta, capture_output=True, text=True, cwd=work_dir)
    for line in (result.stdout or "").strip().splitlines():
        job_storage.append_log(job_id, f"  [pdb_to_fasta] {line}")
    for line in (result.stderr or "").strip().splitlines():
        job_storage.append_log(job_id, f"  [pdb_to_fasta stderr] {line}")
    if result.returncode != 0:
        raise RuntimeError(f"pdb_to_fasta failed: {result.stderr}")
    if not os.path.exists(query_fasta) or os.path.getsize(query_fasta) == 0:
        raise RuntimeError("pdb_to_fasta produced no output")

    fasta_len = _get_fasta_query_length(query_fasta)
    job_storage.append_log(
        job_id,
        f"Query FASTA written: {os.path.basename(query_fasta)} ({fasta_len} residues, header '{record_id}')."
    )

    return {
        "job_id": job_id,
        "fasta_record_id": record_id,
        "pdb_stem": pdb_stem,
        "chain": chain_param,
        "job_root": job_root,
        "work_dir": work_dir,
        "outputs_dir": outputs_dir,
        "working_pdb_path": working_pdb,
        "query_fasta_path": query_fasta,
    }


def run_rhapsody_for_job(
    job_id: str,
    *,
    pdb_stem: str,
    working_pdb_path: str,
    seqmsa_path: str,
    chain: str = "A",
    outputs_dir: Optional[str] = None,
    job_root: Optional[str] = None,
) -> None:
    """
    Post-Diamond half of the pipeline for one job.

    Inputs:
      - ``working_pdb_path``  — already produced by prepare_query_for_batch().
      - ``seqmsa_path``       — written by the shared Diamond batch run.

    Steps: copy Rhapsody dir → code_run, validate PDB↔seqmsa length, run
    rhapsody2_red.py, copy predictions / saturation TSVs / heatmaps to outputs.
    """
    try:
        if not job_root:
            job_root = os.path.join(config.DATA_ROOT, "jobs", job_id)
        if not outputs_dir:
            outputs_dir = os.path.join(job_root, "outputs")
        os.makedirs(outputs_dir, exist_ok=True)

        if not config.RHAPSODY_DIR or not os.path.isdir(config.RHAPSODY_DIR):
            raise FileNotFoundError(f"RHAPSODY_DIR not found: {config.RHAPSODY_DIR!r}")
        if not os.path.isfile(seqmsa_path):
            raise FileNotFoundError(f"seqmsa not found at {seqmsa_path}")
        if not os.path.isfile(working_pdb_path):
            raise FileNotFoundError(f"working PDB not found at {working_pdb_path}")

        chain_param = chain if chain else "A"

                                                                        
        working_residues = _count_pdb_residues(working_pdb_path)
        seqmsa_width = _get_seqmsa_width(seqmsa_path)
        job_storage.append_log(
            job_id,
            f"Length check — working PDB: {working_residues} residues | seqmsa: {seqmsa_width} columns."
        )
        if working_residues != seqmsa_width:
            raise RuntimeError(
                f"PDB and MSA length mismatch: working PDB has {working_residues} residues "
                f"but seqmsa has {seqmsa_width} columns. Diamond produced an alignment for a "
                "different sequence than the working PDB."
            )

        job_storage.update_job_status(job_id, "processing", "Generating predictions...")
        job_storage.append_log(job_id, "Running Rhapsody pipeline…")

        job_rhapsody_dir = os.path.join(job_root, "code_run")
        if os.path.exists(job_rhapsody_dir):
            shutil.rmtree(job_rhapsody_dir)

        _SKIP_EXTS = {".png", ".pdb", ".log", ".csv", ".tsv", ".gz"}
        _SKIP_NAMES = {"predictions.txt", "max_min_values.txt", "__pycache__"}

        def _ignore_artifacts(src_dir, names):
            ignored = set()
            for n in names:
                if n in _SKIP_NAMES:
                    ignored.add(n)
                elif os.path.splitext(n)[1].lower() in _SKIP_EXTS:
                    ignored.add(n)
                elif n == "__pycache__":
                    ignored.add(n)
            return ignored

        shutil.copytree(config.RHAPSODY_DIR, job_rhapsody_dir, ignore=_ignore_artifacts)

                                                                                               
        job_msa_dir = os.path.join(job_rhapsody_dir, "lib", "MSA")
        os.makedirs(job_msa_dir, exist_ok=True)
        rhapsody_pdb = os.path.join(job_rhapsody_dir, f"{pdb_stem}.pdb")
        shutil.copy2(working_pdb_path, rhapsody_pdb)
        rhapsody_seqmsa = os.path.join(job_msa_dir, f"{pdb_stem}.seqmsa")
        shutil.copy2(seqmsa_path, rhapsody_seqmsa)
        job_storage.append_log(
            job_id,
            f"Copied working PDB ({pdb_stem}.pdb) and seqmsa ({pdb_stem}.seqmsa) into code_run."
        )

        job_rhapsody_script = os.path.join(job_rhapsody_dir, "rhapsody2_red.py")
        chain_arg = chain_param if chain_param != " " else "' '"
        cmd_rhapsody = f"{_venv_python()} {job_rhapsody_script} {rhapsody_pdb} --chain {chain_arg}"
        job_storage.append_log(job_id, f"Command: {cmd_rhapsody}")
        rc, _, err = _run_and_stream_log(
            job_id, cmd_rhapsody, "  [rhapsody] ", "  [rhapsody stderr] ",
            cwd=job_rhapsody_dir, shell=True,
        )
        if rc != 0:
            raise RuntimeError(f"Rhapsody failed (rc={rc}): {err}")

        predictions_file = os.path.join(job_rhapsody_dir, "predictions.txt")
        if not os.path.exists(predictions_file):
            raise FileNotFoundError("Rhapsody did not produce predictions.txt")

        shutil.copy2(predictions_file, os.path.join(outputs_dir, "predictions.txt"))
        shutil.copy2(rhapsody_pdb, os.path.join(outputs_dir, f"{pdb_stem}.pdb"))
        shutil.copy2(rhapsody_seqmsa, os.path.join(outputs_dir, f"{pdb_stem}.seqmsa"))
        for name in [
            "saturation_mutagenesis_psic.tsv", "saturation_mutagenesis_shannon.tsv",
            "saturation_mutagenesis_dyn_selected21.tsv", "saturation_mutagenesis_rsa_blosum.tsv",
            "saturation_mutagenesis_red.tsv",
        ]:
            src = os.path.join(job_rhapsody_dir, name)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(outputs_dir, name))
        for fname in os.listdir(job_rhapsody_dir):
            if fname.startswith("heatmap_") and fname.endswith(".png"):
                shutil.copy2(os.path.join(job_rhapsody_dir, fname), os.path.join(outputs_dir, fname))

        job_storage.update_job_status(job_id, "completed", "Predictions generated successfully.")
        job_storage.update_job_pdb_id(job_id, pdb_stem)
        job_storage.append_log(job_id, "Done: predictions.txt ready")

    except Exception as e:
        log_with_context(logger, logging.ERROR, f"run_rhapsody_for_job failed: {e}", job_id=job_id)
        job_storage.append_log(job_id, "")
        job_storage.append_log(job_id, "========== FAILED ==========")
        job_storage.append_log(job_id, str(e))
        for line in traceback.format_exc().strip().splitlines():
            job_storage.append_log(job_id, f"  {line}")
        job_storage.update_job_status(job_id, "failed", "Analysis failed. See details below.", str(e))
        raise
