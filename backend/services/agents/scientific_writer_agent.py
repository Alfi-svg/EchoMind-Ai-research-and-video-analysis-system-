# backend/services/agents/scientific_writer_agent.py
from __future__ import annotations

from pathlib import Path
from typing import Dict, Any, List, Optional

import pandas as pd

from backend.services.chat_service import ollama_generate  # your existing Ollama wrapper

TEMPLATE_MAP = {
    "ieee": "IEEEtran",
    "acm": "ACM",
    "nature": "Nature",
}


def _load_template(template: str) -> str:
    folder = TEMPLATE_MAP.get((template or "").lower())
    if not folder:
        raise ValueError("Invalid template (use ieee/acm/nature)")
    path = Path("backend/services/research_assets/latex_templates") / folder / "main.tex"
    return path.read_text(encoding="utf-8")


def _safe_artifact_relpath(analysis: Dict[str, Any], key: str) -> str:
    p = (analysis.get("artifacts", {}) or {}).get(key)
    if not p:
        return ""
    try:
        pp = Path(p)
        parts = pp.parts
        if "outputs" in parts:
            idx = parts.index("outputs")
            rel = Path(*parts[idx + 1 :])
            return rel.as_posix()
        return pp.name
    except Exception:
        return str(p)


def _read_csv_if_exists(out_dir: Path, relpath: str) -> Optional[pd.DataFrame]:
    """
    relpath like tables/group_means.csv or quiz_trend_by_week.csv
    We resolve relative to out_dir (outputs folder).
    """
    if not relpath:
        return None
    p = out_dir / relpath
    if not p.exists():
        return None
    try:
        return pd.read_csv(p)
    except Exception:
        return None


def _df_to_latex_table(df: pd.DataFrame, caption: str, label: str, max_rows: int = 12) -> str:
    """
    Simple LaTeX table generator (IEEE-friendly).
    - Limits rows to keep paper short
    - Escapes underscores
    """
    if df is None or df.empty:
        return ""

    df2 = df.copy()

    # Limit rows
    if len(df2) > max_rows:
        df2 = df2.head(max_rows)

    # Convert all to string & escape underscores
    def esc(s: str) -> str:
        return str(s).replace("_", "\\_")

    df2.columns = [esc(c) for c in df2.columns]
    for col in df2.columns:
        df2[col] = df2[col].map(esc)

    cols = " | ".join(["l"] * len(df2.columns))

    header = " & ".join(df2.columns) + " \\\\ \\hline\n"
    body_lines = []
    for _, row in df2.iterrows():
        body_lines.append(" & ".join(row.values.tolist()) + " \\\\ \\hline")
    body = "\n".join(body_lines)

    table = f"""
\\begin{{table}}[t]
\\centering
\\caption{{{caption}}}
\\label{{{label}}}
\\begin{{tabular}}{{|{cols}|}}
\\hline
{header}{body}
\\end{{tabular}}
\\end{{table}}
""".strip()

    return table


def run_scientific_writer(
    topic: str,
    template: str,
    analysis: Dict[str, Any],
    citations: List[Dict[str, Any]],
    out_dir: Path,
) -> Dict[str, Any]:
    """
    Produces draft.tex and references.bib (if citations exist).
    Feature-4: figures prompt
    Feature-5: auto LaTeX tables injected into Results
    """
    topic = (topic or "").strip() or "Untitled Research"
    allowed_keys = [c["bibkey"] for c in citations if "bibkey" in c]

    # Artifacts (relative paths inside outputs)
    fig1 = _safe_artifact_relpath(analysis, "fig_study_hours_vs_quiz_score")
    fig2 = _safe_artifact_relpath(analysis, "fig_quiz_score_trend")
    tbl_group_rel = _safe_artifact_relpath(analysis, "group_means_csv")
    tbl_week_rel = _safe_artifact_relpath(analysis, "quiz_trend_by_week_csv")

    # Load CSV tables and create LaTeX table strings (deterministic)
    group_df = _read_csv_if_exists(out_dir, tbl_group_rel)
    week_df = _read_csv_if_exists(out_dir, tbl_week_rel)

    latex_table_group = _df_to_latex_table(
        group_df,
        caption="Group-wise mean values for numeric variables.",
        label="tab:group_means",
        max_rows=12,
    ) if group_df is not None else ""

    latex_table_week = _df_to_latex_table(
        week_df,
        caption="Mean quiz score trend across weeks (and groups if available).",
        label="tab:quiz_trend",
        max_rows=12,
    ) if week_df is not None else ""

    system_rules = f"""
You are a scientific writer. You MUST follow academic integrity:
- Only cite from this allowed BibTeX keys list: {allowed_keys}
- If no keys are provided, do not invent citations.
- Produce a structured conference-style paper: Abstract, Introduction, Methodology, Results, Discussion, Conclusion.
- Keep claims aligned with the dataset analysis (no made-up results).
- If you include a \\cite{{...}}, it MUST be from the allowed list.
- In Results, you MUST refer to provided tables/figures when available (e.g., Table~\\ref{{tab:group_means}}).
"""

    user_prompt = f"""
Title/Topic: {topic}

Dataset Analysis Summary:
{analysis.get('summary', '')}

Correlations (if any):
{analysis.get('correlations', {})}

Artifacts available (use ONLY if non-empty, and use relative paths):
- group_means_csv: {tbl_group_rel}
- quiz_trend_by_week_csv: {tbl_week_rel}
- figure_scatter: {fig1}
- figure_trend: {fig2}

If a figure path exists, include it like:
\\begin{{figure}}[t]
\\centering
\\includegraphics[width=0.92\\linewidth]{{figures/your_figure.png}}
\\caption{{Short caption.}}
\\label{{fig:yourlabel}}
\\end{{figure}}

Important:
- Return ONLY the paper body (NOT the full template).
- Use LaTeX sections:
  \\section{{Abstract}}
  \\section{{Introduction}}
  \\section{{Methodology}}
  \\section{{Results}}
  \\section{{Discussion}}
  \\section{{Conclusion}}
- Add \\cite{{bibkey}} only if keys are allowed.
"""

    paper_body = ollama_generate(
        system_prompt=system_rules.strip(),
        user_prompt=user_prompt.strip(),
        temperature=0.3,
    )

    # ✅ Inject deterministic LaTeX tables into Results section (after \section{Results})
    injected_tables = "\n\n".join([t for t in [latex_table_group, latex_table_week] if t.strip()])

    if injected_tables:
        marker = "\\section{Results}"
        if marker in paper_body:
            paper_body = paper_body.replace(marker, marker + "\n\n" + injected_tables + "\n\n", 1)
        else:
            # fallback: append near the end
            paper_body = paper_body + "\n\n" + injected_tables + "\n"

    base_template = _load_template(template)

    final_tex = base_template
    final_tex = final_tex.replace("%%__TITLE__%%", topic)
    final_tex = final_tex.replace("%%__PAPER_BODY__%%", paper_body)

    draft_tex_path = out_dir / "draft.tex"
    draft_tex_path.write_text(final_tex, encoding="utf-8")

    # references.bib should already be copied by backend for std/pro mode
    bib_out = out_dir / "references.bib"
    if allowed_keys and not bib_out.exists():
        bib_out.write_text("% Add your BibTeX entries here (copied from upload)\n", encoding="utf-8")

    excerpt = paper_body[:800]
    return {
        "draft_tex_path": str(draft_tex_path),
        "bib_path": str(bib_out) if bib_out.exists() else None,
        "excerpt": excerpt,
    }
