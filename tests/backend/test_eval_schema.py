"""Validate that ADK evaluation config and evalset files conform to google-adk schemas."""

from pathlib import Path

from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet

ROOT = Path(__file__).resolve().parent.parent.parent


def test_eval_files_validate_against_adk_schemas() -> None:
    evalset_path = ROOT / "eval" / "voyage_gate.evalset.json"
    config_path = ROOT / "eval" / "test_config.json"

    eval_set = EvalSet.model_validate_json(evalset_path.read_text(encoding="utf-8"))
    eval_cfg = EvalConfig.model_validate_json(config_path.read_text(encoding="utf-8"))

    assert eval_set.eval_set_id == "voyage_gate_core_evalset"
    assert len(eval_set.eval_cases) == 2
    assert "tool_trajectory_avg_score" in eval_cfg.criteria
