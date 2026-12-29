import functools

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

READ = ToolAnnotations(read_only_hint=True)
# Writes a file on this computer only.
LOCAL_WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
# Reaches other people or shared data, so the assistant asks before running it.
SHARED_WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=True)


def friendly(function):
    """Passes the reason for a failure to the model, so that it can correct itself."""
    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except ToolError:
            raise
        except Exception as error:
            raise ToolError(f"{type(error).__name__}: {error}") from error
    return wrapper
