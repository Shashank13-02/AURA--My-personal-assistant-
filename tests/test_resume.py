import tempfile
import unittest
from pathlib import Path

from aura.engine import Engine
from aura.models import Plan, Step, Tool
from aura.permissions import PermissionPolicy
from aura.store import Store


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name))

    def test_completed_actions_and_results_survive_multiple_resumes(self):
        calls = []

        def write(content):
            calls.append(content)
            return {"content": content}

        tool = Tool("write", "Write", {"content": str}, write)
        engine = Engine([tool], self.store, PermissionPolicy(lambda *_: True))
        plan = Plan.parse(
            {
                "steps": [
                    {"id": "one", "tool": "write", "arguments": {"content": "saved"}},
                    {
                        "id": "two",
                        "tool": "write",
                        "arguments": {"content": {"$ref": "one.content"}},
                    },
                ]
            }
        )
        original = self.store.start_run("copy", plan.as_dict())
        self.store.event(
            original, plan.steps[0], {"content": "saved"}, {"content": "saved"}, "completed"
        )
        engine.stop()
        stopped = engine.resume(original)
        self.assertEqual(stopped.status, "cancelled")
        engine.reset_stop()
        resumed = engine.resume(stopped.run_id)
        self.assertEqual(resumed.status, "completed")
        self.assertEqual(calls, ["saved"])
        with self.assertRaises(ValueError):
            engine.resume(resumed.run_id)

    def test_uncertain_mutation_requires_confirmation(self):
        calls, approvals = [], []
        tool = Tool("write", "Write", {}, lambda: calls.append(1) or {"message": "saved"})
        engine = Engine(
            [tool], self.store, PermissionPolicy(lambda name, args: approvals.append(name) or False)
        )
        plan = Plan("Write", (Step("one", "write"),))
        original = self.store.start_run("write", plan.as_dict())
        self.store.event(original, plan.steps[0], {}, {}, "started")
        denied = engine.resume(original)
        self.assertEqual(denied.status, "denied")
        self.assertEqual(engine.resume(denied.run_id).status, "denied")
        self.assertEqual(calls, [])
        self.assertEqual(approvals, ["workflow.retry_uncertain", "workflow.retry_uncertain"])
