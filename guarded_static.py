"""Serve local media through an explicit path allowlist."""

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles


class GuardedStaticFiles(StaticFiles):
    def __init__(self, *args, guard, **kwargs):
        super().__init__(*args, **kwargs)
        self.guard = guard

    async def get_response(self, path, scope):
        if not self.guard(path):
            raise HTTPException(status_code=404)
        return await super().get_response(path, scope)
