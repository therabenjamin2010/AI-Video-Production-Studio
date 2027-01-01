import json
from pathlib import Path

import pytest

from production.cloud_control_plane import (
    DEFAULT_CONFIG, build_cloud_control_snapshot, load_cloud_config, save_cloud_config,
)


def test_snapshot_is_read_only_and_keeps_zero_budget(tmp_path, monkeypatch):
    monkeypatch.delenv("STUDIO_STORAGE_ROOT", raising=False)
    snapshot = build_cloud_control_snapshot(tmp_path)
    assert snapshot["operating_mode"] == "hybrid"
    assert snapshot["budget_policy"]["monthly_compute_budget_usd"] == 0
    assert snapshot["budget_policy"]["paid_compute_authorized"] is False
    assert snapshot["safety"]["provisioning_performed"] is False
    assert not (tmp_path / "studio_storage").exists()


def test_save_plan_cannot_enable_paid_compute(tmp_path):
    submitted = json.loads(json.dumps(DEFAULT_CONFIG))
    submitted["budget_policy"]["paid_compute_authorized"] = True
    submitted["budget_policy"]["monthly_compute_budget_usd"] = 500
    result = save_cloud_config(tmp_path, submitted)
    assert result["config"]["budget_policy"]["paid_compute_authorized"] is False
    assert result["config"]["budget_policy"]["monthly_compute_budget_usd"] == 0
    assert load_cloud_config(tmp_path)["saved"] is True


def test_rejects_unknown_gpu_profile(tmp_path):
    with pytest.raises(ValueError):
        save_cloud_config(tmp_path, {"provider": {"gpu_profile": "unlisted_gpu"}})


def test_inspects_external_storage_root_without_creating_it(tmp_path, monkeypatch):
    external = tmp_path.parent / (tmp_path.name + "-not-created")
    monkeypatch.setenv("STUDIO_STORAGE_ROOT", str(external))
    snapshot = build_cloud_control_snapshot(tmp_path)
    assert snapshot["storage"]["root"]["exists"] is False
    assert not external.exists()


def test_snapshot_reports_present_storage_and_capacity(tmp_path, monkeypatch):
    storage = tmp_path / "persistent"
    storage.mkdir()
    (storage / "models").mkdir()
    monkeypatch.setenv("STUDIO_STORAGE_ROOT", str(storage))
    snapshot = build_cloud_control_snapshot(tmp_path)
    assert snapshot["storage"]["root"]["exists"] is True
    assert snapshot["storage"]["configured_directories_present"] == 1
    assert snapshot["storage"]["planned_capacity_gb"] == 1100
