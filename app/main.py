from __future__ import annotations

import httpx
from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .ecourts import SessionManager
from .schemas import (
    CaptchaRefreshResponse,
    CauseListRequest,
    CauseListResponse,
    CourtComplexListResponse,
    CourtRoomListResponse,
    DistrictListResponse,
    EstablishmentListResponse,
    SessionBootstrapResponse,
)

app = FastAPI(title="eCourts Cause List MVP", version="0.1.0")
templates = Jinja2Templates(directory="app/templates")
app.mount("/static", StaticFiles(directory="app/static"), name="static")

session_manager = SessionManager()
api = APIRouter(prefix="/api")


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    return Response(content=b"", media_type="image/x-icon")


@api.post("/session", response_model=SessionBootstrapResponse)
async def create_session() -> SessionBootstrapResponse:
    session_id, session, captcha = await session_manager.create_session()
    return SessionBootstrapResponse(session_id=session_id, states=session.states, captcha=captcha)


@api.get("/districts", response_model=DistrictListResponse)
async def get_districts(session_id: str = Query(...), state_code: str = Query(...)) -> DistrictListResponse:
    try:
        session = await session_manager.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Session expired. Please refresh the page.") from exc

    try:
        districts = await session.fetch_districts(state_code)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Unable to fetch districts from eCourts.") from exc

    return DistrictListResponse(districts=districts)


@api.get("/court-complexes", response_model=CourtComplexListResponse)
async def get_court_complexes(
    session_id: str = Query(...),
    state_code: str = Query(...),
    district_code: str = Query(...),
) -> CourtComplexListResponse:
    try:
        session = await session_manager.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Session expired. Please refresh the page.") from exc

    try:
        complexes = await session.fetch_complexes(state_code, district_code)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Unable to fetch court complexes from eCourts.") from exc

    return CourtComplexListResponse(complexes=complexes)


@api.get("/establishments", response_model=EstablishmentListResponse)
async def get_establishments(
    session_id: str = Query(...),
    state_code: str = Query(...),
    district_code: str = Query(...),
    court_complex_code: str = Query(...),
) -> EstablishmentListResponse:
    try:
        session = await session_manager.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Session expired. Please refresh the page.") from exc

    try:
        establishments = await session.fetch_establishments(state_code, district_code, court_complex_code)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Unable to fetch court establishments from eCourts.") from exc

    return EstablishmentListResponse(establishments=establishments)


@api.get("/courts", response_model=CourtRoomListResponse)
async def get_courts(
    session_id: str = Query(...),
    state_code: str = Query(...),
    district_code: str = Query(...),
    court_complex_code: str = Query(...),
    establishment_code: str | None = Query(default=None),
) -> CourtRoomListResponse:
    try:
        session = await session_manager.get_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Session expired. Please refresh the page.") from exc

    try:
        courts = await session.fetch_courts(state_code, district_code, court_complex_code, establishment_code)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Unable to fetch court list from eCourts.") from exc

    return CourtRoomListResponse(courts=courts)


@api.post("/cause-list", response_model=CauseListResponse)
async def get_cause_list(request: CauseListRequest) -> CauseListResponse:
    try:
        session = await session_manager.get_session(request.session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Session expired. Please refresh the page.") from exc

    try:
        return await session.submit_cause_list(request)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Unable to fetch cause list from eCourts.") from exc


@api.get("/captcha", response_model=CaptchaRefreshResponse)
async def refresh_captcha(session_id: str = Query(...)) -> CaptchaRefreshResponse:
    try:
        captcha = await session_manager.refresh_captcha(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Session expired. Please refresh the page.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Unable to refresh captcha from eCourts.") from exc
    return CaptchaRefreshResponse(captcha=captcha)


app.include_router(api)


@app.on_event("shutdown")
async def shutdown_event() -> None:
    await session_manager.close()
