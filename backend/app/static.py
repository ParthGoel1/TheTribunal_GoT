from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope


class FrontendFiles(StaticFiles):
    """Serve the built frontend, returning its index for client-side routes."""

    def __init__(self, directory: Path) -> None:
        if not (directory / "index.html").is_file():
            raise RuntimeError(f"No index.html in static directory: {directory}")
        super().__init__(directory=directory, html=True)

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            is_reserved = path.split("/")[0] in {"api", "assets"}
            if error.status_code != 404 or is_reserved:
                raise
            return await super().get_response("index.html", scope)
