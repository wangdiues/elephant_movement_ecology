#!/usr/bin/env python3
"""Run the elephant movement ecology pipeline end to end.

Supports both the legacy Python pipeline and the new R workflow pipeline.

Usage
-----
    python run_pipeline.py                     # Python pipeline (full)
    python run_pipeline.py --r                 # R pipeline (full)
    python run_pipeline.py --r --steps 01 08   # R pipeline (specific steps)
    python run_pipeline.py --r --from 05       # R pipeline (from step)
    python run_pipeline.py --steps 01 03       # Python pipeline (specific steps)
    python run_pipeline.py --from 05           # Python pipeline (from step)
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# Pipeline step registries
# ---------------------------------------------------------------------------

# Legacy Python steps (06_analysis/)
PYTHON_STEPS: list[tuple[str, Path]] = [
    ("01", PROJECT_ROOT / "06_analysis" / "01_clean_gps_data.py"),
    ("02", PROJECT_ROOT / "06_analysis" / "02_extract_environmental_data.py"),
    ("03", PROJECT_ROOT / "06_analysis" / "03_movement_analysis.py"),
    ("04", PROJECT_ROOT / "06_analysis" / "04_home_range_analysis.py"),
    ("05", PROJECT_ROOT / "06_analysis" / "05_habitat_selection.py"),
    ("06", PROJECT_ROOT / "06_analysis" / "06_social_network_analysis.py"),
    ("07", PROJECT_ROOT / "06_analysis" / "07_conflict_prediction.py"),
    ("08", PROJECT_ROOT / "06_analysis" / "08_connectivity_analysis.py"),
    ("09", PROJECT_ROOT / "06_analysis" / "09_visualization.py"),
    ("10", PROJECT_ROOT / "06_analysis" / "10_advanced_habitat_selection.py"),
    ("11", PROJECT_ROOT / "06_analysis" / "11_advanced_conflict_modeling.py"),
    ("12", PROJECT_ROOT / "06_analysis" / "12_movement_synchrony.py"),
    ("13", PROJECT_ROOT / "06_analysis" / "13_temporal_network_analysis.py"),
    ("14", PROJECT_ROOT / "06_analysis" / "14_climate_adaptation.py"),
    ("15", PROJECT_ROOT / "06_analysis" / "15_early_warning_system.py"),
    ("16", PROJECT_ROOT / "06_analysis" / "16_first_passage_time.py"),
    ("17", PROJECT_ROOT / "06_analysis" / "17_integrated_step_selection.py"),
    ("18", PROJECT_ROOT / "06_analysis" / "18_phenology_analysis.py"),
    ("19", PROJECT_ROOT / "06_analysis" / "19_anomaly_detection.py"),
    ("20", PROJECT_ROOT / "06_analysis" / "20_landscape_change_analysis.py"),
    ("21", PROJECT_ROOT / "06_analysis" / "21_conflict_hotspot_analysis.py"),
    ("22", PROJECT_ROOT / "06_analysis" / "22_home_range_dynamics.py"),
    ("23", PROJECT_ROOT / "06_analysis" / "23_comprehensive_summary.py"),
]

# R workflow steps (04_workflows/)
R_STEPS: list[tuple[str, str]] = [
    ("01", "01_ingest_standardize.R"),
    ("02", "02_spatial_prep.R"),
    ("03", "03_qc_spatiotemporal.R"),
    ("04", "04_movement_metrics.R"),
    ("05", "05_behavioral_states_hmm.R"),
    ("06", "06_environmental_extraction.R"),
    ("07", "07_resource_selection.R"),
    ("08", "08_home_range_ctmm.R"),
    ("09", "09_home_range_legacy_compare.R"),
    ("10", "10_step_selection_amt.R"),
    ("11", "11_connectivity_resistance.R"),
    ("12", "12_conflict_risk_modeling.R"),
    ("13", "13_first_passage_time.R"),
    ("14", "14_movement_synchrony.R"),
    ("15", "15_phenology_analysis.R"),
    ("16", "16_landscape_change.R"),
    ("17", "17_conflict_hotspots.R"),
    ("18", "18_home_range_dynamics.R"),
    ("19", "19_figures_publication.R"),
    ("20", "20_quarto_report.R"),
    ("21", "21_export_dashboard.R"),
]


# ---------------------------------------------------------------------------
# Pre-flight environment validation
# ---------------------------------------------------------------------------

def validate_environment(r_mode: bool = False) -> bool:
    """Check that critical packages and data inputs exist before running."""
    ok = True

    if r_mode:
        # Check R is available
        if shutil.which("Rscript") is None:
            print("[PREFLIGHT] Rscript not found on PATH.", flush=True)
            print("            Install R: https://cran.r-project.org/", flush=True)
            ok = False

        # Check R workflow scripts exist
        workflow_dir = PROJECT_ROOT / "04_workflows"
        if not workflow_dir.exists():
            print(f"[PREFLIGHT] R workflow directory not found: {workflow_dir}", flush=True)
            ok = False

        # Check governance files
        config_path = PROJECT_ROOT / "00_governance" / "config.yml"
        if not config_path.exists():
            print(f"[PREFLIGHT] Config not found: {config_path}", flush=True)
            ok = False
    else:
        # Python pipeline checks
        required = ["numpy", "pandas", "geopandas", "rasterio", "scipy", "sklearn"]
        missing_pkgs = []
        for pkg in required:
            try:
                __import__(pkg)
            except ImportError:
                missing_pkgs.append(pkg)
        if missing_pkgs:
            print(f"[PREFLIGHT] Missing packages: {', '.join(missing_pkgs)}", flush=True)
            print("            Run: pip install -e '.[dev]'", flush=True)
            ok = False

    # GPS collar data (both pipelines need this)
    collar_dir = PROJECT_ROOT / "02_data" / "raw_data" / "raw_movement_data" / "collaring_data" / "Elephant_MEDATA"
    if not collar_dir.exists() or not list(collar_dir.glob("*.csv")):
        print(f"[PREFLIGHT] No collar CSVs found in {collar_dir}", flush=True)
        print("            Run: python 06_analysis/scripts/create_synthetic_bhutan_gps_data.py", flush=True)
        ok = False

    if ok:
        mode = "R" if r_mode else "Python"
        print(f"[PREFLIGHT] {mode} environment OK", flush=True)
    return ok


# ---------------------------------------------------------------------------
# Step execution
# ---------------------------------------------------------------------------

def run_python_step(step_id: str, script_path: Path) -> dict[str, object]:
    """Run a Python pipeline step."""
    if not script_path.exists():
        return {
            "step_id": step_id,
            "script": str(script_path.relative_to(PROJECT_ROOT)),
            "returncode": -1,
            "duration_seconds": 0.0,
            "error": "Script file not found",
        }

    start = time.perf_counter()
    completed = subprocess.run(
        [sys.executable, str(script_path)],
        cwd=PROJECT_ROOT,
        check=False,
    )
    duration = time.perf_counter() - start
    return {
        "step_id": step_id,
        "script": str(script_path.relative_to(PROJECT_ROOT)),
        "returncode": completed.returncode,
        "duration_seconds": round(duration, 3),
    }


def run_r_step(step_id: str, script_name: str) -> dict[str, object]:
    """Run an R workflow step via Rscript."""
    script_path = PROJECT_ROOT / "04_workflows" / script_name
    if not script_path.exists():
        return {
            "step_id": step_id,
            "script": f"04_workflows/{script_name}",
            "returncode": -1,
            "duration_seconds": 0.0,
            "error": "Script file not found",
        }

    start = time.perf_counter()
    completed = subprocess.run(
        ["Rscript", "--vanilla", str(script_path)],
        cwd=PROJECT_ROOT,
        check=False,
    )
    duration = time.perf_counter() - start
    return {
        "step_id": step_id,
        "script": f"04_workflows/{script_name}",
        "returncode": completed.returncode,
        "duration_seconds": round(duration, 3),
    }


def run_r_pipeline(steps_to_run: list[tuple[str, str]]) -> dict[str, object]:
    """Delegate to the R native runner (99_run_pipeline.R)."""
    runner = PROJECT_ROOT / "04_workflows" / "99_run_pipeline.R"
    if runner.exists():
        print("[PIPELINE] Delegating to R native runner (99_run_pipeline.R)...", flush=True)
        completed = subprocess.run(
            ["Rscript", "--vanilla", str(runner)],
            cwd=PROJECT_ROOT,
            check=False,
        )
        return {
            "pipeline": "R",
            "runner": "99_run_pipeline.R",
            "returncode": completed.returncode,
            "delegated": True,
        }

    # Fallback: run steps one by one
    summary: dict[str, object] = {
        "pipeline": "R",
        "steps_requested": [sid for sid, _ in steps_to_run],
        "steps": [],
    }

    for step_id, script_name in steps_to_run:
        print(f"\n[R Step {step_id}] {script_name}", flush=True)
        result = run_r_step(step_id, script_name)
        summary["steps"].append(result)  # type: ignore[union-attr]

        if result["returncode"] != 0:
            print(
                f"[R Step {step_id}] FAILED (exit {result['returncode']}) "
                f"after {result['duration_seconds']}s",
                flush=True,
            )
            summary["status"] = "failed"
            summary["failed_step"] = step_id
            break

        print(f"[R Step {step_id}] OK ({result['duration_seconds']}s)", flush=True)
    else:
        summary["status"] = "success"

    return summary


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the elephant movement ecology pipeline (Python or R)."
    )
    parser.add_argument(
        "--r", action="store_true",
        help="Use the R workflow pipeline instead of Python",
    )
    parser.add_argument(
        "--steps", nargs="+", metavar="ID",
        help="Run only these step IDs (e.g. --steps 01 08 10)",
    )
    parser.add_argument(
        "--from", dest="from_step", metavar="ID",
        help="Run from this step ID onwards (e.g. --from 05)",
    )
    parser.add_argument(
        "--skip-validation", action="store_true",
        help="Skip the pre-flight environment check",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    mode = "R" if args.r else "Python"
    print(f"\n{'='*60}", flush=True)
    print(f"Elephant Movement Ecology — {mode} Analysis Pipeline", flush=True)
    print(f"{'='*60}", flush=True)

    # Pre-flight check
    if not args.skip_validation:
        if not validate_environment(r_mode=args.r):
            print("\n[ABORT] Fix the issues above before running the pipeline.", flush=True)
            return 1

    # R pipeline
    if args.r:
        steps_to_run = R_STEPS
        if args.steps:
            steps_to_run = [(sid, s) for sid, s in R_STEPS if sid in args.steps]
        elif args.from_step:
            from_ids = [sid for sid, _ in R_STEPS]
            if args.from_step not in from_ids:
                print(f"[ERROR] Unknown step ID: {args.from_step}", flush=True)
                return 1
            start_idx = from_ids.index(args.from_step)
            steps_to_run = R_STEPS[start_idx:]

        summary = run_r_pipeline(steps_to_run)

        # Persist summary
        reports_dir = PROJECT_ROOT / "04_outputs" / "r" / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        summary_path = reports_dir / "pipeline_execution_summary_r.json"
        with summary_path.open("w", encoding="utf-8") as fh:
            json.dump(summary, fh, indent=2)

        status = summary.get("status", "unknown")
        print(f"\n{'='*60}", flush=True)
        print(f"R Pipeline {status.upper()}", flush=True)
        print(f"Summary: {summary_path}", flush=True)
        print(f"{'='*60}\n", flush=True)
        return 0 if status == "success" else 1

    # Python pipeline
    steps_to_run = PYTHON_STEPS
    if args.steps:
        steps_to_run = [(sid, p) for sid, p in PYTHON_STEPS if sid in args.steps]
    elif args.from_step:
        from_ids = [sid for sid, _ in PYTHON_STEPS]
        if args.from_step not in from_ids:
            print(f"[ERROR] Unknown step ID: {args.from_step}", flush=True)
            return 1
        start_idx = from_ids.index(args.from_step)
        steps_to_run = PYTHON_STEPS[start_idx:]

    summary: dict[str, object] = {
        "pipeline": "Python",
        "python": sys.executable,
        "project_root": str(PROJECT_ROOT),
        "steps_requested": [sid for sid, _ in steps_to_run],
        "steps": [],
    }

    for step_id, script_path in steps_to_run:
        print(f"\n[Step {step_id}] {script_path.name}", flush=True)
        result = run_python_step(step_id, script_path)
        summary["steps"].append(result)  # type: ignore[union-attr]

        if result["returncode"] != 0:
            print(
                f"[Step {step_id}] FAILED (exit {result['returncode']}) "
                f"after {result['duration_seconds']}s",
                flush=True,
            )
            summary["status"] = "failed"
            summary["failed_step"] = step_id
            break

        print(f"[Step {step_id}] OK ({result['duration_seconds']}s)", flush=True)
    else:
        summary["status"] = "success"

    # Persist summary
    reports_dir = PROJECT_ROOT / "04_outputs" / "python" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary_path = reports_dir / "pipeline_execution_summary.json"
    with summary_path.open("w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)

    status = summary.get("status", "unknown")
    print(f"\n{'='*60}", flush=True)
    print(f"Python Pipeline {status.upper()}", flush=True)
    print(f"Summary: {summary_path}", flush=True)
    print(f"{'='*60}\n", flush=True)

    return 0 if status == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
