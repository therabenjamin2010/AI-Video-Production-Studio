import json
import tempfile
import unittest
from pathlib import Path
from production.orchestrator import load_config, assess_stages, create_state, run_ready_stages


class OrchestratorTests(unittest.TestCase):
    def test_dependency_readiness_and_existing_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/"input.txt").write_text("x")
            config={"stages":[
                {"id":"first","inputs":["input.txt"],"outputs":["one.txt"],"command":["python","-c","open('one.txt','w').write('ok')"]},
                {"id":"second","depends_on":["first"],"inputs":["one.txt"],"outputs":["two.txt"],"command":["python","-c","open('two.txt','w').write('ok')"]}]}
            state=create_state(config,root)
            self.assertEqual([x["status"] for x in assess_stages(config,root)],["ready","blocked"])
            state=run_ready_stages(config,state,root)
            self.assertEqual([x["status"] for x in assess_stages(config,root)],["completed","completed"])
            self.assertEqual(state["stages"]["first"]["attempts"],1)
            self.assertEqual(state["stages"]["second"]["attempts"],1)

    def test_missing_input_blocks_stage(self):
        config={"stages":[{"id":"stage","inputs":["missing.json"],"command":["python","-V"]}]}
        self.assertEqual(assess_stages(config)["0"] if False else assess_stages(config)[0]["status"],"blocked")

    def test_failure_is_recorded_and_retry_is_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            config={"stages":[{"id":"bad","command":["python","-c","raise SystemExit(3)"],"outputs":["never.txt"]}]}
            state=run_ready_stages(config,create_state(config,root),root)
            self.assertEqual(state["stages"]["bad"]["status"],"failed")
            state=run_ready_stages(config,state,root)
            self.assertEqual(state["stages"]["bad"]["attempts"],1)
            state=run_ready_stages(config,state,root,retry_failed=True)
            self.assertEqual(state["stages"]["bad"]["attempts"],2)
            self.assertEqual(state["stages"]["bad"]["exit_code"],3)

    def test_rejects_unknown_dependency_and_cycle(self):
        with self.assertRaisesRegex(ValueError,"unknown dependencies"):
            load_config_value={"stages":[{"id":"a","depends_on":["missing"]}]}
            from production.orchestrator import _assert_acyclic
            # Unknown dependencies are checked by load_config; use a temporary config file.
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/"config.json"; path.write_text(json.dumps(load_config_value))
                load_config(path)
        with self.assertRaisesRegex(ValueError,"cycle"):
            _assert_acyclic([{"id":"a","depends_on":["b"]},{"id":"b","depends_on":["a"]}])


if __name__=="__main__": unittest.main()
