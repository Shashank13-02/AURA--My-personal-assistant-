"""A model can propose tools; only this policy authorizes their execution."""

from collections.abc import Callable


class PermissionPolicy:
    def __init__(self, confirm: Callable[[str, dict], bool] | None = None):
        self.confirm = confirm

    def authorize(self, tool, arguments):
        if not tool.requires_confirmation(arguments):
            return True
        return self.confirm is not None and self.confirm(tool.name, arguments) is True
