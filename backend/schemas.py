from pydantic import BaseModel
from typing import Optional

class JobStatus(BaseModel):
    job_id: str
    status: str
    message: str
    preview: Optional[dict] = None

class CustomJobStatus(BaseModel):
    job_id: str
    # "processing", "queued_for_batch", "completed", "failed"
    status: str
    message: str
    # "rhapsody" (custom PDB + UniProt) or "diamond" (PDB-only batch path)
    job_kind: Optional[str] = None
    uniprot_id: Optional[str] = None  # None when PDB-only (Diamond BLAST path)
    pdb_id: Optional[str] = None  # Uploaded PDB filename stem (e.g. "2A2A") for display when uniprot_id is empty
    chain: Optional[str] = None  # Chain ID used for analysis (e.g. "A", "B")
    email: Optional[str] = None
    requester_ip: Optional[str] = None
    created_at: str
    completed_at: Optional[str] = None
    error_details: Optional[str] = None
    # ISO-8601 UTC timestamp; set while the job sits in the Diamond batch queue.
    next_dispatch_at: Optional[str] = None

class FragmentInfo(BaseModel):
    fragment: str
    path: str
    files: list[str]
    has_predictions: bool
    has_pdb: bool

class HealthResponse(BaseModel):
    ok: bool = True

class FragmentBounds(BaseModel):
    uniprot_id: str
    min: int
    max: int
    fragments: Optional[list] = None  # list of {start, end} if available
