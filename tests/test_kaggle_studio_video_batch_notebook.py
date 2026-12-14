import ast
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_kaggle_studio_batch_notebook_code_cells_are_valid_python():
    notebook = json.loads(
        (ROOT / "notebooks/kaggle_studio_video_batch.ipynb").read_text(encoding="utf-8")
    )
    assert notebook["nbformat"] == 4
    code_cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
    assert code_cells
    for index, cell in enumerate(code_cells):
        source = "".join(cell["source"])
        ast.parse(source, filename=f"kaggle_studio_video_batch.ipynb:cell-{index}")


def test_kaggle_studio_batch_notebook_uses_safe_runner_and_returns_result_zip():
    notebook = json.loads(
        (ROOT / "notebooks/kaggle_studio_video_batch.ipynb").read_text(encoding="utf-8")
    )
    source = "\n".join(
        "".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code"
    )
    assert "run_batch(BATCH" in source
    assert "batch_execution_report.json" in source
    assert "studio_video_batch_results.zip" in source
    assert "z.extractall" not in source
    assert "z.read('batch_manifest.json')" in source


def test_kaggle_studio_batch_workflow_transfers_dataset_and_recovers_artifact():
    workflow = (
        ROOT / ".github/workflows/kaggle-studio-video-batch.yml"
    ).read_text(encoding="utf-8")
    assert "workflow_dispatch:" in workflow
    assert "dataset_sources:" in workflow
    assert "kaggle kernels push" in workflow
    assert "kaggle kernels output" in workflow
    assert "studio-video-batch-results" in workflow
    assert "cancel-in-progress: false" in workflow
    assert "Reconcile Wan shot-002 status with its completed output evidence" in workflow
    assert 'report.get("video_generation_status") != "passed"' in workflow
    assert "studio_wan21_t4_smoke_bundle.zip" in workflow
    assert "stale session metadata" in workflow
