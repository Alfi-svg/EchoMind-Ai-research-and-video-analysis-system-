# backend/services/agents/peer_reviewer_agent.py
from __future__ import annotations
from pathlib import Path
from typing import Optional
from backend.services.chat_service import ollama_generate  # your existing ollama function

def run_peer_reviewer(
    topic: str,
    draft_tex_path: Path,
    bib_path: Optional[Path],
    out_dir: Path
) -> str:
    tex = draft_tex_path.read_text(encoding="utf-8", errors="ignore")

    rules = """
You are a harsh IEEE/ACM reviewer.
Check:
- Logic gaps
- Overclaims not supported by results
- Hallucinated citations: if \\cite{...} appears but keys are not present in bib (if bib is provided)
- Missing related work / weak methodology
Return:
1) Summary score (1-10)
2) Major Issues (bullets)
3) Minor Issues
4) Required Fixes
"""

    # minimal bib check signal
    bib_keys_text = ""
    if bib_path and bib_path.exists():
        bib_keys_text = bib_path.read_text(encoding="utf-8", errors="ignore")[:4000]

    prompt = f"""
Topic: {topic}

LaTeX Draft:
{tex[:9000]}

BibTeX (partial):
{bib_keys_text}

Now review.
"""
    return ollama_generate(system_prompt=rules.strip(), user_prompt=prompt.strip(), temperature=0.2)
