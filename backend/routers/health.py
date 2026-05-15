from fastapi import APIRouter
from schemas import HealthResponse

# Create router instance
router = APIRouter()

@router.get("/health")
def health():
    return HealthResponse()
