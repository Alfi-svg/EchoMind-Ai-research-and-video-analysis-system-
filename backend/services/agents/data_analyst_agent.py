# backend/services/agents/data_analyst_agent.py
from __future__ import annotations

from pathlib import Path
from typing import Dict, Any

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt


def _safe_float(x):
    try:
        return float(x)
    except Exception:
        return None


def run_data_analyst(topic: str, dataset_path: Path, out_dir: Path) -> Dict[str, Any]:
    """
    Offline, deterministic analysis:
    - Loads CSV/XLSX/JSON
    - Produces descriptive stats
    - Produces correlation metrics
    - Produces group/week summary tables
    - Produces 2 figures (PNG):
        1) study_hours vs quiz_score scatter
        2) week vs quiz_score line per group (if columns exist)
    """

    suffix = dataset_path.suffix.lower()

    if suffix == ".csv":
        df = pd.read_csv(dataset_path)
    elif suffix in (".xlsx", ".xls"):
        df = pd.read_excel(dataset_path)
    elif suffix == ".json":
        df = pd.read_json(dataset_path)
    else:
        raise ValueError("Unsupported dataset format. Use CSV/XLSX/JSON")

    # Ensure dirs
    tables_dir = out_dir / "tables"
    figs_dir = out_dir / "figures"
    tables_dir.mkdir(parents=True, exist_ok=True)
    figs_dir.mkdir(parents=True, exist_ok=True)

    # Basic dataset info
    columns = list(df.columns.astype(str))
    summary = {
        "topic": topic,
        "rows": int(df.shape[0]),
        "cols": int(df.shape[1]),
        "columns": columns,
    }

    # Save sample
    sample_path = tables_dir / "dataset_sample.csv"
    df.head(20).to_csv(sample_path, index=False)

    # Numeric describe
    numeric = df.select_dtypes(include=["number"])
    desc = {}
    if not numeric.empty:
        desc = numeric.describe().to_dict()

    # Correlations (only if expected cols exist)
    corr_results = {}
    if "study_hours" in df.columns and "quiz_score" in df.columns:
        x = pd.to_numeric(df["study_hours"], errors="coerce")
        y = pd.to_numeric(df["quiz_score"], errors="coerce")
        r = x.corr(y)
        corr_results["study_hours_vs_quiz_score"] = _safe_float(r)

    if "stress_level" in df.columns and "quiz_score" in df.columns:
        x = pd.to_numeric(df["stress_level"], errors="coerce")
        y = pd.to_numeric(df["quiz_score"], errors="coerce")
        r = x.corr(y)
        corr_results["stress_level_vs_quiz_score"] = _safe_float(r)

    # Group-wise means table
    group_table_path = None
    if "group" in df.columns:
        # Compute means for numeric cols
        num_cols = list(df.select_dtypes(include=["number"]).columns)
        if num_cols:
            group_means = df.groupby("group")[num_cols].mean(numeric_only=True).reset_index()
            group_table_path = tables_dir / "group_means.csv"
            group_means.to_csv(group_table_path, index=False)

    # Week-wise trend table (group+week)
    week_table_path = None
    if "week" in df.columns:
        cols_needed = ["week"]
        if "group" in df.columns:
            cols_needed.append("group")
        if "quiz_score" in df.columns:
            cols_needed.append("quiz_score")

        if all(c in df.columns for c in cols_needed):
            trend = df.groupby([c for c in cols_needed if c != "quiz_score"])["quiz_score"].mean().reset_index()
            week_table_path = tables_dir / "quiz_trend_by_week.csv"
            trend.to_csv(week_table_path, index=False)

    # Figure 1: Scatter (study_hours vs quiz_score)
    fig1_path = None
    if "study_hours" in df.columns and "quiz_score" in df.columns:
        x = pd.to_numeric(df["study_hours"], errors="coerce")
        y = pd.to_numeric(df["quiz_score"], errors="coerce")

        plt.figure()
        plt.scatter(x, y)
        plt.xlabel("Study hours")
        plt.ylabel("Quiz score")
        plt.title("Study hours vs Quiz score")
        fig1_path = figs_dir / "fig_study_hours_vs_quiz_score.png"
        plt.savefig(fig1_path, dpi=160, bbox_inches="tight")
        plt.close()

    # Figure 2: Line (week vs quiz_score) per group (if exists)
    fig2_path = None
    if "week" in df.columns and "quiz_score" in df.columns:
        w = pd.to_numeric(df["week"], errors="coerce")
        y = pd.to_numeric(df["quiz_score"], errors="coerce")

        plt.figure()
        if "group" in df.columns:
            for g, gdf in df.copy().assign(week=w, quiz_score=y).dropna(subset=["week", "quiz_score"]).groupby("group"):
                gg = gdf.sort_values("week")
                plt.plot(gg["week"], gg["quiz_score"], marker="o", label=str(g))
            plt.legend()
        else:
            tmp = df.copy().assign(week=w, quiz_score=y).dropna(subset=["week", "quiz_score"]).sort_values("week")
            plt.plot(tmp["week"], tmp["quiz_score"], marker="o")

        plt.xlabel("Week")
        plt.ylabel("Quiz score (mean)")
        plt.title("Quiz score trend over weeks")
        fig2_path = figs_dir / "fig_quiz_score_trend.png"
        plt.savefig(fig2_path, dpi=160, bbox_inches="tight")
        plt.close()

    # Write a short “analysis summary” sentence for the writer
    parts = [f"Dataset has {df.shape[0]} rows and {df.shape[1]} columns."]
    if corr_results.get("study_hours_vs_quiz_score") is not None:
        parts.append(f"Correlation(study_hours, quiz_score) ≈ {corr_results['study_hours_vs_quiz_score']:.3f}.")
    if corr_results.get("stress_level_vs_quiz_score") is not None:
        parts.append(f"Correlation(stress_level, quiz_score) ≈ {corr_results['stress_level_vs_quiz_score']:.3f}.")
    analysis_summary = " ".join(parts)

    return {
        "summary": analysis_summary,
        "dataset_info": summary,
        "numeric_describe": desc,
        "correlations": corr_results,
        "artifacts": {
            "sample_csv": str(sample_path),
            "group_means_csv": str(group_table_path) if group_table_path else None,
            "quiz_trend_by_week_csv": str(week_table_path) if week_table_path else None,
            "fig_study_hours_vs_quiz_score": str(fig1_path) if fig1_path else None,
            "fig_quiz_score_trend": str(fig2_path) if fig2_path else None,
        }
    }
