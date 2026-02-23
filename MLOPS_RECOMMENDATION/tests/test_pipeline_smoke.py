import os
from pathlib import Path
import subprocess
import pytest

@pytest.mark.skip(reason="Integration test - requires database setup not available in CI")
def test_pipeline_run(tmp_path):
    """Smoke test: pipeline runs end-to-end and produces expected artifacts."""
    repo_root = Path(__file__).resolve().parents[1]
    cmd = ["python", "-m", "movie_recommendation_data.pipeline.cli", "run-all"]
    result = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True)
    assert result.returncode == 0, f"Pipeline failed: {result.stderr}"
    
    processed_root = repo_root / "movie_recommendation_data" / "data" / "processed"
    latest = sorted(processed_root.glob("run_*"))[-1]
    assert (latest / "events.parquet").exists()
    assert (latest / "movies.parquet").exists()
    
    model_path = repo_root / "movie_recommendation_data" / "models" / "model_mf.joblib"
    report_path = repo_root / "movie_recommendation_data" / "reports"
    assert model_path.exists()
    assert any(report_path.glob("eval_*.json"))
