from pydantic import BaseModel
from typing import Optional

class JobStatus(BaseModel):
    job_id: str
    status: str
    message: str
    preview: Optional[dict] = None

class CustomJobStatus(BaseModel):
    job_id: str
                                                             
    status: str
    message: str
                                                                          
    job_kind: Optional[str] = None
    uniprot_id: Optional[str] = None                                           
    pdb_id: Optional[str] = None                                                                                 
    chain: Optional[str] = None                                              
    email: Optional[str] = None
    requester_ip: Optional[str] = None
    created_at: str
    completed_at: Optional[str] = None
    error_details: Optional[str] = None
                                                                                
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
    fragments: Optional[list] = None                                     
