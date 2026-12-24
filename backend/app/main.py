from fastapi import FastAPI, Response
from pydantic import BaseModel


class Health(BaseModel):
    status: str
    service: str


def create_app() -> FastAPI:
    app = FastAPI(title="Tribunal")

    @app.get("/api/health")
    def health(response: Response) -> Health:
        """Liveness only: deliberately independent of PostgreSQL and OpenRouter."""
        response.headers["Cache-Control"] = "no-store"
        return Health(status="ok", service="tribunal")

    return app


app = create_app()
