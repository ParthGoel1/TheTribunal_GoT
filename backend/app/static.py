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
        folder = path.split("/")[0]
        try:
            response = await super().get_response(path, scope)
            # The names of built files contain a hash of their content. The page itself has to be
            # checked every time, or it could ask for files that a new deployment replaced.
            kept = folder == "assets"
            response.headers["Cache-Control"] = (
                "public, max-age=31536000, immutable" if kept else "no-cache"
            )
            return response
        except HTTPException as error:
            is_reserved = folder in {"api", "assets"}
            if error.status_code != 404 or is_reserved:
                raise
            return await self.get_response("index.html", scope)
