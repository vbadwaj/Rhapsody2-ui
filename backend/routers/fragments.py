from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
import glob
import os
from typing import List, Dict, Optional
import re
from bisect import bisect_left
from schemas import FragmentInfo, FragmentBounds
from config import config

# Create router instance
router = APIRouter()

_UNIPROT_DIR_RE = re.compile(r"^AF-([A-Z0-9]+)-F\d+-model_v4$")
_uniprot_index: List[str] = []
_uniprot_index_mtime: float = -1.0


def _get_uniprot_index(force_refresh: bool = False) -> List[str]:
    """Return sorted unique UniProt IDs discovered from fragment directory names."""
    global _uniprot_index, _uniprot_index_mtime

    base = config.FRAGMENT_BASE_PATH
    if not os.path.isdir(base):
        return []

    try:
        mtime = os.path.getmtime(base)
    except OSError:
        return _uniprot_index

    if force_refresh or mtime != _uniprot_index_mtime or not _uniprot_index:
        ids = set()
        try:
            for name in os.listdir(base):
                match = _UNIPROT_DIR_RE.match(name)
                if match:
                    ids.add(match.group(1))
        except OSError:
            return _uniprot_index

        _uniprot_index = sorted(ids)
        _uniprot_index_mtime = mtime

    return _uniprot_index

# Helper functions
def _norm_uniprot(uniprot_id: str) -> str:
    return (uniprot_id or "").strip().upper()


def _get_fragment_predictions_path(uniprot_id: str, fragment: str) -> str:
    """Get the path to predictions.txt for a fragment"""
    uid = _norm_uniprot(uniprot_id)
    return os.path.join(config.FRAGMENT_BASE_PATH, f"AF-{uid}-{fragment}-model_v4", "predictions.txt")

def _get_fragment_pdb_path(uniprot_id: str, fragment: str) -> str:
    """Get the path to PDB file for a fragment"""
    uid = _norm_uniprot(uniprot_id)
    return os.path.join(config.FRAGMENT_BASE_PATH, f"AF-{uid}-{fragment}-model_v4", f"AF-{uid}-{fragment}-model_v4.pdb")

def _get_fragment_dir(uniprot_id: str, fragment: str) -> str:
    """Get the directory path for a fragment"""
    uid = _norm_uniprot(uniprot_id)
    return os.path.join(config.FRAGMENT_BASE_PATH, f"AF-{uid}-{fragment}-model_v4")


def _resolve_fragment_pdb_path(uniprot_id: str, fragment: str) -> Optional[str]:
    """Prefer *orinum_bfac*.pdb in the fragment folder, else default AlphaFold v4 PDB."""
    uid = _norm_uniprot(uniprot_id)
    fragment_dir = _get_fragment_dir(uid, fragment)
    if not os.path.isdir(fragment_dir):
        return None
    expected = os.path.join(
        fragment_dir,
        f"AF-{uid}-{fragment}-model_v4_orinum_bfac.pdb",
    )
    if os.path.isfile(expected):
        return expected
    matches = sorted(glob.glob(os.path.join(fragment_dir, "*orinum_bfac*.pdb")))
    if matches:
        return matches[0]
    default = _get_fragment_pdb_path(uid, fragment)
    return default if os.path.isfile(default) else None


def _resolve_fragment_orinum_bfac_only(uniprot_id: str, fragment: str) -> Optional[str]:
    """Only the B-factor–annotated PDB; no fallback to plain v4."""
    uid = _norm_uniprot(uniprot_id)
    fragment_dir = _get_fragment_dir(uid, fragment)
    if not os.path.isdir(fragment_dir):
        return None
    expected = os.path.join(
        fragment_dir,
        f"AF-{uid}-{fragment}-model_v4_orinum_bfac.pdb",
    )
    if os.path.isfile(expected):
        return expected
    matches = sorted(glob.glob(os.path.join(fragment_dir, "*orinum_bfac*.pdb")))
    return matches[0] if matches else None


# New routes with uniprot_id parameter
@router.get("/fragment-data/{uniprot_id}/{fragment}/predictions")
def get_fragment_predictions(uniprot_id: str, fragment: str):
    """Get predictions.txt for a specific fragment"""
    fragment_path = _get_fragment_predictions_path(uniprot_id, fragment)
    
    if not os.path.exists(fragment_path):
        raise HTTPException(status_code=404, detail=f"Fragment {fragment} not found for {uniprot_id}")
    
    return FileResponse(fragment_path, media_type="text/plain")

@router.get("/fragment-data/{uniprot_id}/{fragment}/pdb")
def get_fragment_pdb(uniprot_id: str, fragment: str):
    """Get PDB file for a specific fragment (prefer *orinum_bfac*.pdb)."""
    pdb_path = _resolve_fragment_pdb_path(uniprot_id, fragment)
    if not pdb_path:
        raise HTTPException(status_code=404, detail=f"PDB file for fragment {fragment} not found for {uniprot_id}")
    return FileResponse(
        pdb_path,
        media_type="chemical/x-pdb",
        filename=os.path.basename(pdb_path),
    )


@router.get("/fragment-data/{uniprot_id}/{fragment}/pdb-orinum-bfac")
def get_fragment_orinum_bfac_pdb(uniprot_id: str, fragment: str):
    """B-factor–annotated structure only (for export); 404 if missing."""
    pdb_path = _resolve_fragment_orinum_bfac_only(uniprot_id, fragment)
    if not pdb_path:
        raise HTTPException(
            status_code=404,
            detail=f"No *orinum_bfac*.pdb found for {uniprot_id} {fragment} under FRAGMENT_BASE_PATH.",
        )
    return FileResponse(
        pdb_path,
        media_type="chemical/x-pdb",
        filename=os.path.basename(pdb_path),
    )


@router.get("/fragment-data/{uniprot_id}/{fragment}/info")
def get_fragment_info(uniprot_id: str, fragment: str):
    """Get information about a fragment"""
    fragment_dir = _get_fragment_dir(uniprot_id, fragment)
    
    if not os.path.exists(fragment_dir):
        raise HTTPException(status_code=404, detail=f"Fragment {fragment} not found for {uniprot_id}")
    
    # Check what files are available
    files = os.listdir(fragment_dir) if os.path.exists(fragment_dir) else []
    
    return FragmentInfo(
        fragment=fragment,
        path=fragment_dir,
        files=files,
        has_predictions="predictions.txt" in files,
        has_pdb=f"AF-{uniprot_id}-{fragment}-model_v4.pdb" in files
    )

# Backward compatibility routes - default to Q07878 (must come after specific routes)
@router.get("/fragment-data/{fragment}/predictions")
def get_fragment_predictions_legacy(fragment: str):
    """Get predictions.txt for a specific fragment (legacy route, defaults to Q07878)"""
    fragment_path = _get_fragment_predictions_path("Q07878", fragment)
    
    if not os.path.exists(fragment_path):
        raise HTTPException(status_code=404, detail=f"Fragment {fragment} not found")
    
    return FileResponse(fragment_path, media_type="text/plain")

@router.get("/fragment-data/{fragment}/pdb")
def get_fragment_pdb_legacy(fragment: str):
    """Get PDB file for a specific fragment (legacy route, prefers *orinum_bfac*.pdb)."""
    pdb_path = _resolve_fragment_pdb_path("Q07878", fragment)
    if not pdb_path:
        raise HTTPException(status_code=404, detail=f"PDB file for fragment {fragment} not found")
    return FileResponse(
        pdb_path,
        media_type="chemical/x-pdb",
        filename=os.path.basename(pdb_path),
    )


@router.get("/fragment-data/{fragment}/pdb-orinum-bfac")
def get_fragment_orinum_bfac_pdb_legacy(fragment: str):
    """orinum_bfac PDB only (legacy default UniProt Q07878)."""
    pdb_path = _resolve_fragment_orinum_bfac_only("Q07878", fragment)
    if not pdb_path:
        raise HTTPException(
            status_code=404,
            detail=f"No *orinum_bfac*.pdb found for Q07878 {fragment}.",
        )
    return FileResponse(
        pdb_path,
        media_type="chemical/x-pdb",
        filename=os.path.basename(pdb_path),
    )


@router.get("/fragment-data/{fragment}/info")
def get_fragment_info_legacy(fragment: str):
    """Get information about a fragment (legacy route, defaults to Q07878)"""
    fragment_dir = _get_fragment_dir("Q07878", fragment)
    
    if not os.path.exists(fragment_dir):
        raise HTTPException(status_code=404, detail=f"Fragment {fragment} not found")
    
    # Check what files are available
    files = os.listdir(fragment_dir) if os.path.exists(fragment_dir) else []
    
    return FragmentInfo(
        fragment=fragment,
        path=fragment_dir,
        files=files,
        has_predictions="predictions.txt" in files,
        has_pdb=f"AF-Q07878-{fragment}-model_v4.pdb" in files
    )

@router.get("/uniprot/{uniprot_id}/fragments/list")
def list_fragments(uniprot_id: str):
    """List all available fragments for a UniProt ID"""
    base = config.FRAGMENT_BASE_PATH
    if not os.path.exists(base):
        raise HTTPException(status_code=404, detail="Fragment base path not found")
    
    fragments = []
    try:
        for name in os.listdir(base):
            # Look for directories matching AF-{uniprot_id}-F*-model_v4
            if name.startswith(f"AF-{uniprot_id}-F") and name.endswith("-model_v4"):
                # Extract fragment number (e.g., "F1", "F2", etc.)
                import re
                match = re.search(r'-(F\d+)-model_v4$', name)
                if match:
                    fragments.append(match.group(1))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to scan fragments: {str(e)}")
    
    if not fragments:
        raise HTTPException(status_code=404, detail=f"No fragments found for {uniprot_id}")
    
    # Sort fragments by number (F1, F2, ..., F10, F11, ...)
    fragments.sort(key=lambda f: int(f[1:]))
    
    return {
        "uniprot_id": uniprot_id,
        "fragments": fragments,
        "count": len(fragments)
    }


@router.get("/uniprot/suggest")
def suggest_uniprots(q: str = Query(default="", min_length=0), limit: int = Query(default=8, ge=1, le=25)):
    """Prefix search UniProt IDs available in FRAGMENT_BASE_PATH (trie-like UX endpoint)."""
    needle = (q or "").strip().upper()
    if not needle:
        return {"query": "", "suggestions": [], "count": 0}

    ids = _get_uniprot_index()
    if not ids:
        return {"query": needle, "suggestions": [], "count": 0}

    # Prefix lookup on sorted IDs using bisect (fast for large indexes).
    start = bisect_left(ids, needle)
    out: List[str] = []
    for i in range(start, len(ids)):
        current = ids[i]
        if not current.startswith(needle):
            break
        out.append(current)
        if len(out) >= limit:
            break

    # Friendly fallback: if no prefix matches, try substring matches.
    if not out:
        for current in ids:
            if needle in current:
                out.append(current)
                if len(out) >= limit:
                    break

    return {"query": needle, "suggestions": out, "count": len(out)}

@router.get("/uniprot/{uniprot_id}/fragments/bounds", response_model=FragmentBounds)
def get_fragment_bounds(uniprot_id: str):
    """Compute dynamic bounds for a UniProt by scanning fragment folders.

    Assumes fragment directories are named with absolute ranges in their names, e.g.:
    Q07878_1-1400, Q07878_200-1600, etc., or AF-Q07878-F1-model, in which case
    we fallback to 1400 if no explicit ranges are encoded.
    """
    base = config.FRAGMENT_BASE_PATH
    if not os.path.exists(base):
        raise HTTPException(status_code=404, detail="Fragment base path not found")

    # Collect fragments for this UniProt by scanning directory names
    fragments: List[Dict[str, int]] = []
    max_end = 0

    try:
        for name in os.listdir(base):
            # Accept patterns like: Q07878_200-1600, Q07878-200-1600, or just folders containing uniprot id
            if uniprot_id not in name:
                continue
            start, end = None, None
            # Try to parse patterns containing a range a-b
            parts = name.replace(uniprot_id, "").replace("__", "_")
            # Extract first occurrence of N-N
            import re
            m = re.search(r"(\d+)[-_](\d+)", parts)
            if m:
                start = int(m.group(1))
                end = int(m.group(2))
            # If we couldn't parse, but it's a known AF-* folder, assume 1400 length windows are used
            if start is None or end is None:
                if name.startswith("AF-" + uniprot_id):
                    # Try to infer from F# index if present, else skip counting
                    # We won't add to fragments list without a concrete range
                    continue
                else:
                    continue
            if start > end:
                start, end = end, start
            fragments.append({"start": start, "end": end})
            if end > max_end:
                max_end = end
    except Exception:
        raise HTTPException(status_code=500, detail="Failed to scan fragment directories")

    if max_end == 0:
        # No discoverable fragments for this UniProt
        raise HTTPException(status_code=404, detail=f"No fragments found for {uniprot_id}")

    return FragmentBounds(uniprot_id=uniprot_id, min=1, max=max_end, fragments=fragments or None)
