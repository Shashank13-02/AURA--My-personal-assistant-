import tempfile
import unittest
from pathlib import Path

from aura.engine import Engine
from aura.models import Plan, Step, Tool
from aura.permissions import PermissionPolicy
from aura.store import Store


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.store = Store(Path(self.temporary.name) / "state")
        self.calls = []
        self.tool = Tool("test.write", "Test action", {"content": str}, self.action)

    def action(self, content):
        self.calls.append(content)
        return {"message": content, "content": content}

    def engine(self, tools=None, confirm=None):
        return Engine(tools or [self.tool], self.store, PermissionPolicy(confirm))

    def test_dependent_results(self):
        plan = Plan.parse(
            {
                "goal": "Copy",
                "steps": [
                    {"id": "first", "tool": "test.write", "arguments": {"content": "Hello"}},
                    {
                        "id": "second",
                        "tool": "test.write",
                        "arguments": {"content": {"$ref": "first.content"}},
                    },
                ],
            }
        )
        result = self.engine().execute("copy", plan)
        self.assertEqual(result.status, "completed")
        self.assertEqual(self.calls, ["Hello", "Hello"])

    def test_unknown_later_tool_prevents_all_actions(self):
        plan = Plan(
            "bad", (Step("first", "test.write", {"content": "no"}), Step("second", "shell.run", {}))
        )
        result = self.engine().execute("bad", plan)
        self.assertEqual(result.status, "failed")
        self.assertEqual(self.calls, [])

    def test_wrong_argument_type_prevents_actions(self):
        result = self.engine().execute(
            "bad", Plan("bad", (Step("first", "test.write", {"content": 1}),))
        )
        self.assertEqual(result.status, "failed")
        self.assertEqual(self.calls, [])

    def test_denied_permission_is_recorded(self):
        tool = Tool("test.write", "Test action", {"content": str}, self.action, confirm=True)
        result = self.engine([tool]).execute(
            "no", Plan("no", (Step("first", "test.write", {"content": "no"}),))
        )
        self.assertEqual(result.status, "denied")
        self.assertEqual(self.calls, [])
        with self.store.connect() as connection:
            self.assertEqual(
                connection.execute("SELECT status FROM events").fetchone()[0], "denied"
            )

    def test_explicit_permission_allows_action(self):
        tool = Tool("test.write", "Test action", {"content": str}, self.action, confirm=True)
        result = self.engine([tool], lambda name, args: True).execute(
            "yes", Plan("yes", (Step("first", "test.write", {"content": "yes"}),))
        )
        self.assertEqual(result.status, "completed")

    def test_failure_stops_following_actions_and_preserves_completed_work(self):
        def fail():
            raise RuntimeError("real failure")

        tools = [self.tool, Tool("test.fail", "Fail", {}, fail)]
        plan = Plan(
            "partial",
            (
                Step("first", "test.write", {"content": "done"}),
                Step("second", "test.fail"),
                Step("third", "test.write", {"content": "no"}),
            ),
        )
        result = self.engine(tools).execute("partial", plan)
        self.assertEqual(result.status, "failed")
        self.assertEqual(list(result.results), ["first"])
        self.assertEqual(self.calls, ["done"])
        self.assertEqual(self.store.recent_runs()[0]["status"], "failed")

    def test_transient_read_failure_retries_once(self):
        attempts = []

        def read():
            attempts.append(1)
            if len(attempts) == 1:
                raise TimeoutError("temporary")
            return {"message": "read"}

        result = self.engine([Tool("test.read", "Read", {}, read, retryable=True)]).execute(
            "read", Plan("read", (Step("first", "test.read"),))
        )
        self.assertEqual(result.status, "completed")
        self.assertEqual(len(attempts), 2)

    def test_side_effect_is_never_automatically_retried(self):
        def write():
            self.calls.append("once")
            raise TimeoutError("failed after mutation")

        result = self.engine([Tool("test.write", "Write", {}, write)]).execute(
            "write", Plan("write", (Step("first", "test.write"),))
        )
        self.assertEqual(result.status, "failed")
        self.assertEqual(self.calls, ["once"])

    def test_stop_prevents_later_steps(self):
        engine = self.engine()

        def action(content):
            engine.stop()
            return self.action(content)

        engine.tools["test.write"] = Tool("test.write", "Write", {"content": str}, action)
        result = engine.execute(
            "stop",
            Plan(
                "stop",
                (
                    Step("first", "test.write", {"content": "first"}),
                    Step("second", "test.write", {"content": "second"}),
                ),
            ),
        )
        self.assertEqual(result.status, "cancelled")
        self.assertEqual(self.calls, ["first"])

    def test_stop_during_confirmation_prevents_action(self):
        tool = Tool("test.write", "Write", {"content": str}, self.action, confirm=True)
        engine = self.engine([tool])

        def confirmation(name, args):
            engine.stop()
            return True

        engine.policy.confirm = confirmation
        result = engine.execute(
            "stop", Plan("stop", (Step("first", "test.write", {"content": "no"}),))
        )
        self.assertEqual(result.status, "cancelled")
        self.assertEqual(self.calls, [])

    def test_missing_reference_field_fails_before_dependent_action(self):
        plan = Plan.parse(
            {
                "steps": [
                    {"id": "first", "tool": "test.write", "arguments": {"content": "ok"}},
                    {
                        "id": "second",
                        "tool": "test.write",
                        "arguments": {"content": {"$ref": "first.missing"}},
                    },
                ]
            }
        )
        result = self.engine().execute("bad ref", plan)
        self.assertEqual(result.status, "failed")
        self.assertEqual(self.calls, ["ok"])

    def test_plan_schema_and_reference_validation(self):
        invalid = [
            {
                "steps": [
                    {
                        "id": "first",
                        "tool": "test.write",
                        "arguments": {"content": {"$ref": "future.content"}},
                    }
                ]
            },
            {"steps": [{"id": "first", "tool": "test.write", "arguments": {}, "shell": "bad"}]},
            {
                "steps": [
                    {"id": "first", "tool": "test.write", "arguments": {}},
                    {"id": "first", "tool": "test.write", "arguments": {}},
                ]
            },
            {
                "steps": [
                    {
                        "id": "first",
                        "tool": "test.write",
                        "arguments": {"content": {"$ref": "x", "other": 1}},
                    }
                ]
            },
        ]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                Plan.parse(value)

    def test_step_limit(self):
        with self.assertRaises(ValueError):
            Plan.parse(
                {"steps": [{"id": f"s{i}", "tool": "x", "arguments": {}} for i in range(13)]}
            )


if __name__ == "__main__":
    unittest.main()
