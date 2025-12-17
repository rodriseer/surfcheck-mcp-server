import contextlib
from fastapi import FastAPI
import uvicorn

from surfcheck_server import mcp as surf_mcp_server


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    async with contextlib.AsyncExitStack() as stack:
        # start the MCP session manager when FastAPI starts
        await stack.enter_async_context(surf_mcp_server.session_manager.run())
        yield


app = FastAPI(lifespan=lifespan)

# mount MCP server over HTTP
app.mount("/surf", surf_mcp_server.streamable_http_app())


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=10000, log_level="info")