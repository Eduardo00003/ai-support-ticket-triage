import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from mangum import Mangum

from app.config import Settings
from app.models import TicketInput
from app.providers import BedrockProvider, DemoProvider
from app.service import TriageService
from app.store import Store


def create_app(settings=None, provider=None):
    settings = settings or Settings()
    store = Store(settings.db_path)
    provider = provider or (DemoProvider() if settings.provider == "demo" else
                            BedrockProvider(settings.model_id, settings.aws_region))
    service = TriageService(store, provider, settings)
    api = FastAPI(title="AI Support Ticket Triage", version="1.0.0")
    api.state.store, api.state.service = store, service

    def authorize(x_api_key: str = Header(default="")):
        if settings.api_key and not secrets.compare_digest(x_api_key, settings.api_key):
            raise HTTPException(401, "A valid X-API-Key header is required")

    @api.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(Path(__file__).parent / "static" / "index.html")

    @api.get("/health")
    def health():
        return {"status": "ok", "provider": settings.provider, "auth_required": bool(settings.api_key)}

    @api.post("/tickets", status_code=201, dependencies=[Depends(authorize)])
    def submit(ticket: TicketInput):
        return store.submit(ticket)

    @api.get("/tickets", dependencies=[Depends(authorize)])
    def tickets(limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0)):
        return store.list(limit, offset)

    @api.get("/tickets/{ticket_id}", dependencies=[Depends(authorize)])
    def get(ticket_id: str):
        row = store.get(ticket_id)
        if not row:
            raise HTTPException(404, "Ticket not found")
        return row

    @api.post("/tickets/{ticket_id}/process", dependencies=[Depends(authorize)])
    def process(ticket_id: str):
        try:
            return service.process(ticket_id)
        except KeyError:
            raise HTTPException(404, "Ticket not found") from None

    return api


app = create_app()
handler = Mangum(app, lifespan="off")
