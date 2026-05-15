from fastapi import APIRouter
from schemas import HealthResponse

                        
router = APIRouter()

@router.get("/health")
def health():
    return HealthResponse()
