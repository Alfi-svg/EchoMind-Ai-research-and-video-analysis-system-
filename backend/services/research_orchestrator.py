from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Dict, Any

from backend.services.agents.data_analyst_agent import run_data_analyst
from backend.services.agents.literature_reviewer_agent import run_literature_reviewer
from backend.services.agents.scientific_writer_agent import run_scientific_writer
from backend.services.agents.peer_reviewer_agent import run_peer_reviewer


@dataclass
class ResearchInputs:
    session_id: str
    mode: str                 # research_min / research_std / research_pro
    topic: str
    template: str             # ieee / acm / nature
    dataset_path: Path
    bib_path: Optional[Path] = None
    papers_zip_path: Optional[Path] = None


def _ensure_dirs(base: Path) -> Dict[str, Path]:
    raw_dir = base / "raw"
    out_dir = base / "outputs"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "tables").mkdir(parents=True, exist_ok=True)
    (out_dir / "figures").mkdir(parents=True, exist_ok=True)
    return {"raw": raw_dir, "out": out_dir}


def run_research_pipeline(inputs: ResearchInputs) -> Dict[str, Any]:
    """
    Manual trigger pipeline:
    - Validate required inputs by mode
    - Run agents sequentially
    - Save artifacts in storage/research_sessions/<session_id>/outputs/
    """

    # 1) Validate
    if inputs.mode not in ("research_min", "research_std", "research_pro"):
        raise ValueError("Invalid research mode")

    if inputs.mode in ("research_std", "research_pro") and not inputs.bib_path:
        raise ValueError("BibTeX (.bib) is required for this mode")

    # 2) Prepare storage
    base = Path("backend/storage/research_sessions") / inputs.session_id
    dirs = _ensure_dirs(base)
    out_dir = dirs["out"]

    # 3) Agent-1: Data Analyst
    analysis = run_data_analyst(
        topic=inputs.topic,
        dataset_path=inputs.dataset_path,
        out_dir=out_dir
    )
    (out_dir / "analysis.json").write_text(json.dumps(analysis, indent=2), encoding="utf-8")

    # 4) Agent-2: Literature reviewer (offline-first)
    citations = []
    if inputs.bib_path:
        citations = run_literature_reviewer(
            topic=inputs.topic,
            bib=inputs.bib_path,                 # ✅ FIXED
            papers_zip=inputs.papers_zip_path,   # ✅ FIXED
            out_dir=out_dir
        )

    # 5) Agent-3: Scientific writer (LaTeX draft)
    draft = run_scientific_writer(
        topic=inputs.topic,
        template=inputs.template,
        analysis=analysis,
        citations=citations,
        out_dir=out_dir
    )

    # 6) Agent-4: Peer reviewer (only for research_pro)
    reviewer_notes_path = None
    if inputs.mode == "research_pro":
        reviewer_notes = run_peer_reviewer(
            topic=inputs.topic,
            draft_tex_path=Path(draft["draft_tex_path"]),
            bib_path=Path(draft["bib_path"]) if draft.get("bib_path") else None,
            out_dir=out_dir
        )
        reviewer_notes_path = out_dir / "reviewer_notes.md"
        reviewer_notes_path.write_text(reviewer_notes, encoding="utf-8")

    return {
        "status": "ok",
        "session_id": inputs.session_id,
        "mode": inputs.mode,
        "topic": inputs.topic,
        "template": inputs.template,
        "outputs": {
            "analysis_json": str(out_dir / "analysis.json"),
            "draft_tex": draft.get("draft_tex_path"),
            "references_bib": draft.get("bib_path"),
            "reviewer_notes": str(reviewer_notes_path) if reviewer_notes_path else None,
        },
        "preview": {
            "analysis_summary": analysis.get("summary", ""),
            "draft_excerpt": draft.get("excerpt", "")
        }
    }
