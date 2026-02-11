# backend/services/agents/literature_reviewer_agent.py
from __future__ import annotations
from pathlib import Path
from typing import List, Dict, Any, Optional

def run_literature_reviewer(
    topic: str,
    bib: Path,
    papers_zip: Optional[Path],
    out_dir: Path
) -> List[Dict[str, Any]]:
    """
    Offline-first:
    - For now: we DO NOT search the internet
    - We only accept citations from provided .bib (academic integrity)
    - Later: you can add PDF parsing + embedding search
    """

    # Minimal: we just return "allowed keys list" by reading bib text
    bib_text = bib.read_text(encoding="utf-8", errors="ignore")
    keys = []
    for line in bib_text.splitlines():
        line = line.strip()
        # @article{KEY,
        if line.startswith("@") and "{" in line and "," in line:
            key = line.split("{", 1)[1].split(",", 1)[0].strip()
            if key:
                keys.append(key)

    # Limit to first 30 keys to keep prompt small
    keys = keys[:30]

    # Return structured list
    return [{"bibkey": k, "use_for": "related work"} for k in keys]
