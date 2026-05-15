from typing import Dict, Optional, List, Tuple
from schemas import CustomJobStatus
import uuid
import os
import re
import json
from datetime import datetime

from services.metrics import infer_job_kind


class JobStorageService:
    """Service for managing custom PDB job storage and status.

    Status is persisted to disk (status.json) so that the Celery worker
    process and the FastAPI process can share state without needing a
    shared in-process memory space.  Logs are written to job.log on disk
    in real-time (unchanged from before).
    """

    def __init__(self):
        self._jobs: Dict[str, CustomJobStatus] = {}
        self._job_logs: Dict[str, List[str]] = {}

                                                                               

    def _job_dir(self, job_id: str) -> Optional[str]:
        try:
            from config import config
            root = config.DATA_ROOT
        except Exception:
            return None
        if not root:
            return None
        return os.path.join(root, "jobs", job_id)

    def _job_log_path(self, job_id: str) -> Optional[str]:
        d = self._job_dir(job_id)
        return os.path.join(d, "job.log") if d else None

    def _status_path(self, job_id: str) -> Optional[str]:
        d = self._job_dir(job_id)
        return os.path.join(d, "status.json") if d else None

    def _has_predictions_file(self, job_id: str) -> bool:
        d = self._job_dir(job_id)
        if not d:
            return False
        return os.path.isfile(os.path.join(d, "outputs", "predictions.txt"))

                                                                               

    def _save_status(self, job: CustomJobStatus) -> None:
        path = self._status_path(job.job_id)
        if not path:
            return
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            data = {
                "job_id": job.job_id,
                "status": job.status,
                "message": job.message,
                "uniprot_id": job.uniprot_id,
                "pdb_id": job.pdb_id,
                "chain": job.chain,
                "email": getattr(job, "email", None),
                "requester_ip": getattr(job, "requester_ip", None),
                "job_kind": getattr(job, "job_kind", None),
                "created_at": getattr(job, "created_at", None),
                "completed_at": getattr(job, "completed_at", None),
                "error_details": getattr(job, "error_details", None),
                "next_dispatch_at": getattr(job, "next_dispatch_at", None),
            }
            tmp = path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, path)
        except Exception:
            pass

    def _load_status(self, job_id: str) -> Optional[CustomJobStatus]:
        path = self._status_path(job_id)
        if not path or not os.path.isfile(path):
            return None
        try:
            with open(path) as f:
                data = json.load(f)
            loaded_kind = data.get("job_kind")
            if not loaded_kind:
                loaded_kind = infer_job_kind(data)
            job = CustomJobStatus(
                job_id=data.get("job_id", job_id),
                status=data.get("status", "processing"),
                message=data.get("message", ""),
                job_kind=loaded_kind,
                uniprot_id=data.get("uniprot_id"),
                pdb_id=data.get("pdb_id"),
                chain=data.get("chain"),
                email=data.get("email"),
                requester_ip=data.get("requester_ip"),
                created_at=data.get("created_at"),
                completed_at=data.get("completed_at"),
                error_details=data.get("error_details"),
                next_dispatch_at=data.get("next_dispatch_at"),
            )
            return job
        except Exception:
            return None

                                                                                

    def create_job(
        self,
        uniprot_id: Optional[str],
        email: Optional[str] = None,
        chain: Optional[str] = None,
        requester_ip: Optional[str] = None,
        job_kind: Optional[str] = None,
    ) -> str:
        job_id = str(uuid.uuid4())
        kind = (job_kind or "").strip().lower()
        if kind not in ("rhapsody", "diamond"):
            kind = "rhapsody" if (uniprot_id and str(uniprot_id).strip()) else "diamond"
        job = CustomJobStatus(
            job_id=job_id,
            status="processing",
            message="Starting analysis...",
            job_kind=kind,
            uniprot_id=uniprot_id,
            pdb_id=None,
            chain=(chain or "").strip() or None,
            email=(email.strip() if email and str(email).strip() else None),
            requester_ip=(requester_ip.strip() if requester_ip and str(requester_ip).strip() else None),
            created_at=datetime.now().isoformat(),
        )
        self._jobs[job_id] = job
        self._job_logs[job_id] = []
        self._save_status(job)
        return job_id

    def get_job(self, job_id: str) -> Optional[CustomJobStatus]:
        cached = self._jobs.get(job_id)
                                                                             
        if cached and cached.status in ("completed", "failed"):
            return cached
                                                                                
                                                                          
        job = self._load_status(job_id)
        active_statuses = ("processing", "queued", "queued_for_batch")
        if job:
            if job.status in active_statuses and self._has_predictions_file(job_id):
                self.update_job_status(job_id, "completed", "Results available.")
                job = self._load_status(job_id) or job
            self._jobs[job_id] = job
            return job
        if (
            cached
            and cached.status in active_statuses
            and self._has_predictions_file(job_id)
        ):
            self.update_job_status(job_id, "completed", "Results available.")
            job = self._load_status(job_id)
            if job:
                self._jobs[job_id] = job
                return job
        return cached

    def count_active_jobs_for_requester(self, requester_ip: Optional[str], job_kind: str) -> int:
        """
        Count active jobs ("queued" or "processing") for a requester and job kind.

        job_kind: "diamond" (uniprot_id is empty) or "rhapsody" (uniprot_id present)
        """
        ip = (requester_ip or "").strip()
        if not ip:
            return 0
        kind = (job_kind or "").strip().lower()
        if kind not in ("diamond", "rhapsody"):
            return 0

        statuses = {}

                               
        for job_id, job in self._jobs.items():
            uid = getattr(job, "uniprot_id", None)
            statuses[job_id] = {
                "status": getattr(job, "status", None),
                "uniprot_id": uid,
                "requester_ip": getattr(job, "requester_ip", None),
                "job_kind": getattr(job, "job_kind", None)
                or ("rhapsody" if (uid and str(uid).strip()) else "diamond"),
            }

                                                                                   
        try:
            from config import config
            jobs_root = os.path.join(config.DATA_ROOT, "jobs")
            if os.path.isdir(jobs_root):
                for entry in os.scandir(jobs_root):
                    if not entry.is_dir():
                        continue
                    status_path = os.path.join(entry.path, "status.json")
                    if not os.path.isfile(status_path):
                        continue
                    try:
                        with open(status_path) as f:
                            data = json.load(f)
                        jid = data.get("job_id") or entry.name
                        statuses[jid] = {
                            "status": data.get("status"),
                            "uniprot_id": data.get("uniprot_id"),
                            "requester_ip": data.get("requester_ip"),
                            "job_kind": infer_job_kind(data),
                        }
                    except Exception:
                        continue
        except Exception:
            pass

        active_statuses = {"queued", "queued_for_batch", "processing"}
        count = 0
        for st in statuses.values():
            if st.get("status") not in active_statuses:
                continue
            if (st.get("requester_ip") or "").strip() != ip:
                continue
            st_kind = (st.get("job_kind") or "").strip().lower()
            if not st_kind:
                has_uniprot = bool((st.get("uniprot_id") or "").strip())
                st_kind = "rhapsody" if has_uniprot else "diamond"
            if st_kind != kind:
                continue
            count += 1
        return count

    def update_job_status(self, job_id: str, status: str, message: str,
                          error_details: Optional[str] = None) -> bool:
        job = self._jobs.get(job_id)
        if job is None:
                                                                                               
            job = self._load_status(job_id)
            if job is None:
                return False
            self._jobs[job_id] = job

        job.status = status
        job.message = message
        job.completed_at = datetime.now().isoformat()
        if error_details:
            job.error_details = error_details
        self._save_status(job)
        return True

    def job_exists(self, job_id: str) -> bool:
        if job_id in self._jobs:
            return True
        path = self._status_path(job_id)
        return bool(path and os.path.isfile(path))

    def set_job_outputs_dir(self, job_id: str, outputs_dir: str) -> None:
        job = self._jobs.get(job_id) or self._load_status(job_id)
        if job:
            self._jobs[job_id] = job
            setattr(job, "_outputs_dir", outputs_dir)

    def get_job_outputs_dir(self, job_id: str) -> Optional[str]:
        job = self._jobs.get(job_id)
        return getattr(job, "_outputs_dir", None) if job else None

    def update_job_pdb_id(self, job_id: str, pdb_id: str) -> None:
        job = self._jobs.get(job_id) or self._load_status(job_id)
        if job and pdb_id:
            self._jobs[job_id] = job
            job.pdb_id = (pdb_id or "").strip() or None
            self._save_status(job)

    def set_batch_eta(self, job_id: str, next_dispatch_at: Optional[str]) -> None:
        """Stamp/clear the next Diamond batch dispatch time for a job."""
        job = self._jobs.get(job_id) or self._load_status(job_id)
        if not job:
            return
        self._jobs[job_id] = job
        job.next_dispatch_at = (next_dispatch_at or None)
        self._save_status(job)

    def get_uniprot_id_from_disk_status(self, job_id: str) -> Optional[str]:
        """Read UniProt id from persisted status.json (used when API falls back to disk-only job view)."""
        job = self._load_status(job_id)
        if not job:
            return None
        uid = getattr(job, "uniprot_id", None)
        return (uid or "").strip() or None

                                                                               

    def append_log(self, job_id: str, line: str) -> None:
        if job_id not in self._job_logs:
            self._job_logs[job_id] = []
        safe_line = line if len(line) <= 2000 else line[:2000] + "…"
        self._job_logs[job_id].append(safe_line)
        log_path = self._job_log_path(job_id)
        if log_path:
            try:
                os.makedirs(os.path.dirname(log_path), exist_ok=True)
                with open(log_path, "a") as f:
                    f.write(safe_line + "\n")
            except Exception:
                pass

    def read_logs(self, job_id: str, offset: int = 0) -> Tuple[List[str], int]:
        buf = self._job_logs.get(job_id)
        if buf is None:
                                                     
            buf = []
            log_path = self._job_log_path(job_id)
            if log_path and os.path.isfile(log_path):
                try:
                    with open(log_path) as f:
                        buf = [l.rstrip("\n") for l in f.readlines()]
                except Exception:
                    pass
        if offset < 0 or offset > len(buf):
            offset = 0
        lines = buf[offset:]
        return lines, offset + len(lines)

    def has_log_file(self, job_id: str) -> bool:
        log_path = self._job_log_path(job_id)
        return bool(log_path and os.path.isfile(log_path))

    def get_chain_from_disk_log(self, job_id: str) -> Optional[str]:
        log_path = self._job_log_path(job_id)
        if not log_path or not os.path.isfile(log_path):
            return None
        try:
            with open(log_path, "r") as f:
                lines = f.readlines()
        except Exception:
            return None

        marker = "Running rhapsody pipeline with chain:"
                                                                                         
                                                       
        for line in reversed(lines):
            if marker not in line:
                continue
            tail = line.split(marker, 1)[1].strip()
            if len(tail) == 1 and tail.isalpha():
                return tail
            if tail in ("' '", '" "'):                                 
                return " "
            m = re.match(r"^'?([A-Za-z])'?\s*$", tail)
            if m:
                return m.group(1)

        try:
            content = "".join(lines[:500])
            for pattern in [
                r"Using AlphaFold chain '([A-Za-z])' for Rhapsody",
                r"\(chain\s+'([A-Za-z])'\)",
                r"chain\s+'([A-Za-z])'",
                r"--chain\s+([A-Za-z])\b",
                r"chain:\s*([A-Za-z])\b",
            ]:
                m = re.search(pattern, content)
                if m:
                    c = (m.group(1) or "").strip()
                    if c and len(c) == 1:
                        return c
        except Exception:
            pass
        return None


                 
job_storage = JobStorageService()
