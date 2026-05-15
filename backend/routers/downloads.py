"""Optional large static downloads served from a path on the server."""
import logging
import os

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from config import config

logger = logging.getLogger(__name__)

router = APIRouter(tags=["downloads"])


@router.get("/downloads/all-predictions")
def download_all_predictions():
    """
    Stream the bulk Rhapsody predictions archive (e.g. flat per-fragment files in a .tar.gz).
    Path is set with BULK_PREDICTIONS_TAR; returns 404 if unset or missing.
    """
    path = (config.BULK_PREDICTIONS_TAR or "").strip()
    if not path:
        raise HTTPException(
            status_code=404,
            detail="Bulk predictions download is not configured on this server.",
        )
    if not os.path.isfile(path):
        logger.warning("BULK_PREDICTIONS_TAR points to missing file: %s", path)
        raise HTTPException(
            status_code=404,
            detail="Bulk predictions archive is not available on this server.",
        )
    return FileResponse(
        path,
        media_type="application/gzip",
        filename="All_Predictions.tar.gz",
    )
