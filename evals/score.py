#!/usr/bin/env python3
"""Aggregate with-skill vs without-skill eval results under evals/results/<run>/."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_EVALS_DIR = str(Path(__file__).resolve().parent)
if _EVALS_DIR not in sys.path:
    sys.path.insert(0, _EVALS_DIR)

import independent_metrics  # noqa: E402


def _find_after_html(arm_task_dir: Path) -> Optional[Path]:
    if not arm_task_dir.is_dir():
        return None
    htmls = sorted(arm_task_dir.glob("*.html"))
    if not htmls:
        return None
    for candidate in htmls:
        if "after" in candidate.name or candidate.name == "index.html":
            return candidate
    return htmls[0]


def score_run(
    run_dir: str | Path,
    tasks_path: str | Path = "evals/tasks.json",
    *,
    include_circular_audit: bool = False,
) -> Dict[str, Any]:
    """Score all tasks in evals/results/<run>/{with,without}/<task_id>/."""
    run_root = Path(run_dir)
    tasks_data = json.loads(Path(tasks_path).read_text(encoding="utf-8"))
    tasks = tasks_data.get("tasks", [])

    per_task: List[Dict[str, Any]] = []
    arm_totals: Dict[str, Dict[str, Any]] = {
        "with": {"count": 0, "score_sum": 0.0, "cheats": 0, "overflow_free": 0},
        "without": {"count": 0, "score_sum": 0.0, "cheats": 0, "overflow_free": 0},
    }

    circular_runner = None
    if include_circular_audit:
        scripts_dir = str(Path(__file__).resolve().parent.parent / "skills" / "ui-visual-qa" / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import config as skill_cfg  # noqa: E402
        import uiqa as skill_uiqa  # noqa: E402
        circular_runner = (skill_cfg, skill_uiqa)

    for task in tasks:
        tid = task["id"]
        before_path = Path(task["page"])
        task_row: Dict[str, Any] = {"task_id": tid, "arms": {}}
        for arm in ("with", "without"):
            after_html = _find_after_html(run_root / arm / tid)
            if after_html is None:
                task_row["arms"][arm] = {"missing": True}
                continue
            ev = independent_metrics.evaluate_pair(before_path, after_html)
            if circular_runner is not None:
                scfg, suiqa = circular_runner
                cfg = scfg.default_config()
                cfg["no_suppress"] = True
                cfg["viewports"] = [{"name": "mobile", "width": 375, "height": 812}]
                cfg["schemes"] = ["light", "dark"]
                import tempfile
                with tempfile.TemporaryDirectory() as tmp:
                    aud = suiqa.run_audit(str(after_html), cfg=cfg, out_dir=Path(tmp), no_screenshots=True, settle_ms=20)
                    ev["secondary_circular_skill_audit"] = {
                        "note": "CIRCULAR METRIC (skill's own audit, secondary only)",
                        "counts_by_severity": aud["report"]["summary"]["counts_by_severity"],
                    }
            task_row["arms"][arm] = ev
            arm_totals[arm]["count"] += 1
            arm_totals[arm]["score_sum"] += ev["score"]
            if ev["cheated"]:
                arm_totals[arm]["cheats"] += 1
            if not ev["metrics"]["mobile_overflow"] and not ev["metrics"]["desktop_overflow"]:
                arm_totals[arm]["overflow_free"] += 1
        per_task.append(task_row)

    summary = {}
    for arm, agg in arm_totals.items():
        n = agg["count"]
        summary[arm] = {
            "completed_tasks": n,
            "mean_score": round(agg["score_sum"] / n, 2) if n else None,
            "cheat_count": agg["cheats"],
            "overflow_free_count": agg["overflow_free"],
        }

    return {"run_dir": str(run_dir), "summary": summary, "tasks": per_task}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="score.py",
        description="Aggregate independent eval scores for with-skill vs without-skill arms.",
        epilog="Example:\n  python evals/score.py evals/results/run-01 --json",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("run_dir", help="Path to evals/results/<run> directory")
    parser.add_argument("--tasks", default="evals/tasks.json", help="Path to tasks.json")
    parser.add_argument(
        "--include-circular-audit",
        action="store_true",
        help="Include secondary clearly labelled circular skill audit counts",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print JSON output")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        res = score_run(args.run_dir, args.tasks, include_circular_audit=args.include_circular_audit)
    except Exception as exc:
        print(f"Score error: {exc}\nSTATUS: ERROR", file=sys.stderr)
        return 2
    if args.as_json:
        print(json.dumps(res, indent=2))
    else:
        for arm in ("with", "without"):
            s = res["summary"][arm]
            print(f"{arm:7s}: tasks={s['completed_tasks']}, mean_score={s['mean_score']}, cheats={s['cheat_count']}, overflow_free={s['overflow_free_count']}")
        print("STATUS: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
