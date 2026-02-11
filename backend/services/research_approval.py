# backend/services/research_approval.py
from __future__ import annotations
from pathlib import Path
import json
from datetime import datetime

BASE = Path("backend/storage/research_sessions")

def approval_path(session_id: str) -> Path:
    return BASE / session_id / "outputs" / "approved.json"

def is_approved(session_id: str) -> bool:
    p = approval_path(session_id)
    return p.exists()

def set_approved(session_id: str, approved_by: str = "human") -> Path:
    p = approval_path(session_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "approved": True,
        "approved_by": approved_by,
        "approved_at": datetime.utcnow().isoformat() + "Z"
    }
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return p
