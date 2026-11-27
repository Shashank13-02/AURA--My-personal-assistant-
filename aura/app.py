"""Compose interfaces, intelligence, tool agents and the permission engine."""

from aura.engine import Engine
from aura.intelligence import Ollama, direct_plan
from aura.permissions import PermissionPolicy
from aura.store import Store
from aura.tools.archives import ArchiveAgent
from aura.tools.browser import BrowserAgent
from aura.tools.documents import DocumentAgent
from aura.tools.files import FileAgent
from aura.tools.knowledge import KnowledgeAgent
from aura.tools.productivity import ProductivityAgent
from aura.tools.system import SystemAgent
from aura.tools.windows import WindowAgent


class Assistant:
    def __init__(self, config, confirm=None):
        self.config, self.store = config, Store(config.state_dir)
        self.files, self.model = (
            FileAgent(config.workspace, config.state_dir, self.store),
            Ollama(config),
        )
        self.productivity = ProductivityAgent(self.store, self.files)
        self.documents = DocumentAgent(self.files)
        tools = (
            self.files.tools()
            + SystemAgent(self.files).tools()
            + KnowledgeAgent(self.files, self.store).tools()
            + self.productivity.tools()
            + WindowAgent().tools()
            + ArchiveAgent(self.files).tools()
            + self.documents.tools()
        )
        if not config.offline:
            tools += BrowserAgent().tools() + self.model.tools()
        self.engine = Engine(tools, self.store, PermissionPolicy(confirm), config.max_steps)

    def plan(self, request):
        if not request.strip() or len(request) > 16000:
            raise ValueError("Request must be 1-16,000 characters.")
        plan = direct_plan(request)
        if plan is None:
            history = [
                {"role": message["role"], "content": message["content"][:1500]}
                for message in self.store.history(limit=6)
            ]
            plan = self.model.plan(request, self.catalog(), history)
        self.engine.validate(plan)
        return plan

    def catalog(self):
        return [
            tool.catalog() for tool in self.engine.tools.values() if tool.name != "files.import"
        ]

    def run(self, request, plan=None, progress=None):
        plan = plan or self.plan(request)
        self.store.add_message("user", request)
        if plan.steps:
            result = self.engine.execute(request, plan, progress=progress)
            answer = result.summary()
        else:
            answer = plan.answer or "No action was planned. Please specify the task."
        self.store.add_message("assistant", answer)
        return answer
