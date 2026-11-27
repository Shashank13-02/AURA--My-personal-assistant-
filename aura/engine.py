"""Bounded execution, result references, failure reporting and cancellation."""

import threading

from aura.models import Plan, RunResult, resolve


class Engine:
    def __init__(self, tools, store, policy, max_steps=12):
        self.tools = {tool.name: tool for tool in tools}
        self.store, self.policy, self.max_steps = store, policy, max_steps
        self.stopped = threading.Event()

    def stop(self):
        self.stopped.set()

    def reset_stop(self):
        self.stopped.clear()

    def validate(self, plan):
        if len(plan.steps) > self.max_steps:
            raise ValueError("Plan exceeds the configured step limit.")
        for step in plan.steps:
            if step.tool not in self.tools:
                raise ValueError(f"Unsupported tool: {step.tool}")
            self.tools[step.tool].validate(step.arguments, allow_refs=True)

    def execute(self, request, plan, progress=None, completed=None, uncertain=None):
        identifier = self.store.start_run(request, plan.as_dict())
        outcome = RunResult(identifier, "running", dict(completed or {}))

        def emit(status, **values):
            if progress:
                try:
                    progress({"status": status, "run_id": identifier, **values})
                except Exception:
                    pass  # A display callback cannot authorize or interrupt a tool.

        try:
            self.validate(plan)
            for step in plan.steps:
                if step.id in outcome.results:
                    self.store.event(
                        identifier, step, step.arguments, outcome.results[step.id], "restored"
                    )
                elif step.id in (uncertain or set()):
                    self.store.event(
                        identifier,
                        step,
                        step.arguments,
                        {"notice": "Uncertain action inherited from prior run."},
                        "started",
                        attempt=0,
                    )
            emit("running", total=len(plan.steps))
            for step in plan.steps:
                if self.stopped.is_set():
                    outcome.status = "cancelled"
                    outcome.error = "Execution stopped before the next action."
                    break
                tool = self.tools[step.tool]
                if step.id in outcome.results:
                    emit("step_completed", step_id=step.id, tool=step.tool, restored=True)
                    continue
                arguments = resolve(step.arguments, outcome.results)
                tool.validate(arguments)
                if step.id in (uncertain or set()) and not tool.retryable:
                    approval = self.policy.confirm
                    details = {
                        "tool": step.tool,
                        "arguments": arguments,
                        "notice": "This interrupted action may already have changed data.",
                    }
                    if (
                        approval is None
                        or approval("workflow.retry_uncertain", details) is not True
                    ):
                        outcome.status, outcome.error = (
                            "denied",
                            "Retry of uncertain action denied.",
                        )
                        break
                if not self.policy.authorize(tool, arguments):
                    self.store.event(
                        identifier, step, arguments, {"error": "Permission denied"}, "denied"
                    )
                    outcome.status = "cancelled" if self.stopped.is_set() else "denied"
                    outcome.error = f"{step.id}: confirmation was not granted."
                    break
                if self.stopped.is_set():
                    outcome.status, outcome.error = (
                        "cancelled",
                        "Execution stopped before the action.",
                    )
                    break
                attempts = 2 if tool.retryable else 1
                for attempt in range(1, attempts + 1):
                    try:
                        self.store.event(identifier, step, arguments, {}, "started", attempt)
                        emit("step_started", step_id=step.id, tool=step.tool, attempt=attempt)
                        result = tool.handler(**arguments)
                        if not isinstance(result, dict):
                            raise ValueError("Tool returned an invalid result.")
                        self.store.event(identifier, step, arguments, result, "completed", attempt)
                        outcome.results[step.id] = result
                        emit("step_completed", step_id=step.id, tool=step.tool, result=result)
                        break
                    except (TimeoutError, ConnectionError) as error:
                        self.store.event(
                            identifier, step, arguments, {"error": str(error)}, "failed", attempt
                        )
                        if attempt == attempts or self.stopped.is_set():
                            raise
                    except Exception as error:
                        self.store.event(
                            identifier, step, arguments, {"error": str(error)}, "failed", attempt
                        )
                        raise
            else:
                outcome.status = "completed"
        except KeyboardInterrupt:
            self.stop()
            outcome.status, outcome.error = (
                "cancelled",
                "Execution interrupted. Completed actions are listed above.",
            )
        except Exception as error:
            outcome.status, outcome.error = "failed", str(error)
        finally:
            self.store.finish_run(identifier, outcome.status)
            emit(outcome.status, error=outcome.error)
        return outcome

    def resume(self, identifier, progress=None):
        previous = self.store.run_details(identifier)
        if previous["status"] == "completed":
            raise ValueError("This workflow is already complete.")
        plan = Plan.parse(previous["plan"], self.max_steps)
        completed, uncertain = {}, set()
        for event in previous["events"]:
            if event["status"] in ("completed", "restored"):
                completed[event["step_id"]] = event["result"]
                uncertain.discard(event["step_id"])
            elif event["status"] in ("started", "failed"):
                uncertain.add(event["step_id"])
        return self.execute(
            "Resume: " + previous["request"],
            plan,
            progress,
            completed=completed,
            uncertain=uncertain,
        )
