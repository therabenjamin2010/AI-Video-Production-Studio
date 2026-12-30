import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from production.orchestrator import load_config, assess_stages, create_state, run_ready_stages, _assert_acyclic


class OrchestratorTests(unittest.TestCase):
    def test_dependency_readiness_and_existing_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "input.txt").write_text("x")
            config = {"stages": [
                {"id": "first", "inputs": ["input.txt"], "outputs": ["one.txt"],
                 "command": ["python", "-c", "open('one.txt','w').write('ok')"]},
                {"id": "second", "depends_on": ["first"], "inputs": ["one.txt"],
                 "outputs": ["two.txt"], "command": ["python", "-c", "open('two.txt','w').write('ok')"]}]}
            state = create_state(config, root)
            self.assertEqual([x["status"] for x in assess_stages(config, root)], ["ready", "blocked"])
            state = run_ready_stages(config, state, root)
            self.assertEqual([x["status"] for x in assess_stages(config, root)], ["completed", "completed"])
            self.assertEqual(state["stages"]["first"]["attempts"], 1)
            self.assertEqual(state["stages"]["second"]["attempts"], 1)

    def test_out_of_order_dependencies_assess_and_execute_in_one_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "source.txt").write_text("source")
            config = {"stages": [
                {"id": "assemble", "depends_on": ["generate"], "inputs": ["generated.txt"],
                 "outputs": ["film.mp4"],
                 "command": ["python", "-c", "open('film.mp4','w').write('master')"]},
                {"id": "generate", "inputs": ["source.txt"], "outputs": ["generated.txt"],
                 "command": ["python", "-c", "open('generated.txt','w').write('clip')"]},
            ]}
            initial = assess_stages(config, root)
            self.assertEqual([item["id"] for item in initial], ["assemble", "generate"])
            self.assertEqual([item["status"] for item in initial], ["blocked", "ready"])

            state = run_ready_stages(config, create_state(config, root), root)

            self.assertEqual(state["stages"]["generate"]["attempts"], 1)
            self.assertEqual(state["stages"]["assemble"]["attempts"], 1)
            self.assertEqual(state["stages"]["generate"]["status"], "completed")
            self.assertEqual(state["stages"]["assemble"]["status"], "completed")
            self.assertTrue((root / "film.mp4").is_file())
            self.assertEqual([item["status"] for item in assess_stages(config, root)],
                             ["completed", "completed"])

    def test_successful_command_without_declared_outputs_is_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"stages": [{
                "id": "no-output",
                "outputs": ["expected.json"],
                "command": ["python", "-c", "print('command exited normally')"]
            }]}
            state = run_ready_stages(config, create_state(config, root), root)
            self.assertEqual(state["stages"]["no-output"]["status"], "failed")
            self.assertEqual(state["stages"]["no-output"]["exit_code"], 0)
            self.assertIn("did not create expected output", state["stages"]["no-output"]["error"])
            self.assertEqual(assess_stages(config, root)[0]["status"], "ready")

    def test_stage_timeout_is_bounded_and_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"stages": [{
                "id": "slow", "timeout_seconds": 1, "outputs": ["never.txt"],
                "command": ["python", "-c", "import time; time.sleep(5)"]
            }]}
            state = run_ready_stages(config, create_state(config, root), root)
            record = state["stages"]["slow"]
            self.assertEqual(record["status"], "failed")
            self.assertIsNone(record["exit_code"])
            self.assertIn("1-second timeout", record["error"])
            self.assertEqual(record["attempts"], 1)

    def test_invalid_stage_timeout_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "workflow.json"
            path.write_text(json.dumps({"stages": [
                {"id": "bad", "timeout_seconds": 0, "command": ["python", "-V"]}
            ]}))
            with self.assertRaisesRegex(ValueError, "timeout_seconds"):
                load_config(path)

    def test_missing_input_blocks_stage(self):
        config = {"stages": [{"id": "stage", "inputs": ["missing.json"], "command": ["python", "-V"]}]}
        self.assertEqual(assess_stages(config)[0]["status"], "blocked")

    def test_failure_is_recorded_and_retry_is_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {"stages": [{"id": "bad", "command": ["python", "-c", "raise SystemExit(3)"], "outputs": ["never.txt"]}]}
            state = run_ready_stages(config, create_state(config, root), root)
            self.assertEqual(state["stages"]["bad"]["status"], "failed")
            state = run_ready_stages(config, state, root)
            self.assertEqual(state["stages"]["bad"]["attempts"], 1)
            state = run_ready_stages(config, state, root, retry_failed=True)
            self.assertEqual(state["stages"]["bad"]["attempts"], 2)
            self.assertEqual(state["stages"]["bad"]["exit_code"], 3)

    def test_approval_gate_blocks_even_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "input.txt").write_text("approved candidate")
            config = {"stages": [{"id": "approval", "inputs": ["input.txt"],
                                  "approval_file": "approvals/approved.json"}]}
            state = create_state(config, root)
            self.assertEqual(assess_stages(config, root)[0]["status"], "awaiting_approval")
            state = run_ready_stages(config, state, root, force=True)
            self.assertEqual(state["stages"]["approval"]["status"], "awaiting_approval")
            (root / "approvals").mkdir()
            (root / "approvals/approved.json").write_text('{"approved":true}')
            self.assertEqual(assess_stages(config, root)[0]["status"], "completed")

    def test_approval_gate_requires_valid_json_approved_true(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "approvals").mkdir()
            approval = root / "approvals" / "gate.json"
            config = {"stages": [{"id": "gate", "approval_file": "approvals/gate.json"}]}
            for content in ("", "not-json", '{"approved": false}', '{"status": "approved"}'):
                approval.write_text(content)
                self.assertEqual(assess_stages(config, root)[0]["status"], "awaiting_approval")
            approval.write_text('{"approved": true}')
            self.assertEqual(assess_stages(config, root)[0]["status"], "completed")

    def test_load_config_rejects_paths_outside_project_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config_path = root / "workflow.json"
            config_path.write_text(json.dumps({"stages": [
                {"id": "unsafe", "inputs": ["../outside.txt"], "command": ["python", "-V"]}
            ]}))
            with self.assertRaisesRegex(ValueError, "escapes the project root"):
                load_config(config_path)

    def test_rejects_unknown_dependency_and_cycle(self):
        with self.assertRaisesRegex(ValueError, "unknown dependencies"):
            config = {"stages": [{"id": "a", "depends_on": ["missing"]}]}
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "config.json"
                path.write_text(json.dumps(config))
                load_config(path)
        with self.assertRaisesRegex(ValueError, "cycle"):
            _assert_acyclic([{"id": "a", "depends_on": ["b"]}, {"id": "b", "depends_on": ["a"]}])

    def test_approval_is_invalidated_when_reviewed_input_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "resource.json").write_text("version one")
            (root / "approvals").mkdir()
            digest = hashlib.sha256((root / "resource.json").read_bytes()).hexdigest()
            approval = root / "approvals/gate.json"
            approval.write_text(json.dumps({"approved": True,
                "input_fingerprints": {"resource.json": digest}}))
            config = {"stages": [{"id": "gate", "approval_file": "approvals/gate.json",
                "approval_fingerprint_inputs": ["resource.json"]}]}
            self.assertEqual(assess_stages(config, root)[0]["status"], "completed")
            (root / "resource.json").write_text("version two")
            self.assertEqual(assess_stages(config, root)[0]["status"], "awaiting_approval")


if __name__ == "__main__":
    unittest.main()
