"""Metrics API: page-view beacon and admin summary (token-protected)."""

from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from config import config
from services.metrics import aggregate_metrics, record_page_view, write_summary

router = APIRouter()


class PageViewBody(BaseModel):
    path: str = "/"
    route: Optional[str] = None


def _check_metrics_token(x_metrics_token: Optional[str] = None) -> None:
    expected = (config.METRICS_TOKEN or "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="Metrics admin API is disabled. Set METRICS_TOKEN in the environment.",
        )
    if (x_metrics_token or "").strip() != expected:
        raise HTTPException(status_code=401, detail="Invalid metrics token")


@router.post("/metrics/pageview")
def post_page_view(body: PageViewBody):
    """Append a SPA navigation event (fire-and-forget from the frontend)."""
    record_page_view(config.DATA_ROOT, body.path, body.route)
    return {"ok": True}


@router.get("/admin/metrics")
def get_admin_metrics(
    x_metrics_token: Optional[str] = Header(None, alias="X-Metrics-Token"),
    refresh: bool = False,
):
    """
    Return aggregated metrics JSON. Requires METRICS_TOKEN header.

    ?refresh=1 also writes DATA_ROOT/metrics/summary.json on disk.
    """
    _check_metrics_token(x_metrics_token)
    summary = aggregate_metrics(config.DATA_ROOT)
    if refresh:
        write_summary(config.DATA_ROOT, summary)
    return summary
