from __future__ import annotations

import asyncio
import base64
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from httpx import Timeout

from .schemas import (
    CaptchaPayload,
    CauseListRequest,
    CauseListResponse,
    CourtComplex,
    CourtRoom,
    District,
    Establishment,
    PdfLink,
    State,
)

BASE_HOST = "https://services.ecourts.gov.in"
BASE_PATH = "/ecourtindia_v6"
BASE_URL = f"{BASE_HOST}{BASE_PATH}"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
REQUEST_TIMEOUT = Timeout(30.0, connect=10.0)


def _data_uri(content: bytes, mime: str) -> str:
    encoded = base64.b64encode(content).decode("utf-8")
    return f"data:{mime};base64,{encoded}"


def _normalise_src(src: str) -> str:
    """
    Normalise an image/src URL from the portal so we can reuse it with httpx.
    """
    if not src:
        return ""
    src = src.strip()
    parsed = urlparse(src)
    if parsed.scheme and parsed.netloc:
        # Absolute URL – strip to path + query to keep requests on the same host
        path = parsed.path or ""
        if parsed.query:
            path = f"{path}?{parsed.query}"
        return path
    if src.startswith(BASE_PATH):
        return src
    if src.startswith("/"):
        return f"{BASE_PATH}{src}"
    return f"{BASE_PATH}/{src}"


def _parse_select_options(html: str) -> List[Tuple[str, str]]:
    if not html:
        return []
    soup = BeautifulSoup(f"<select>{html}</select>", "html.parser")
    options: List[Tuple[str, str]] = []
    for option in soup.find_all("option"):
        value = (option.get("value") or "").strip()
        label = option.get_text(strip=True)
        if not value or value == "0":
            continue
        if label.lower().startswith("select"):
            continue
        options.append((value, label))
    return options


def _parse_states(soup: BeautifulSoup) -> List[State]:
    select = soup.find("select", {"id": "sess_state_code"})
    if not select:
        return []
    states: List[State] = []
    for option in select.find_all("option"):
        value = (option.get("value") or "").strip()
        label = option.get_text(strip=True)
        if not value or value == "0" or label.lower().startswith("select"):
            continue
        states.append(State(code=value, name=label))
    return states


def _parse_complex_options(html: str) -> List[CourtComplex]:
    complexes: List[CourtComplex] = []
    for value, label in _parse_select_options(html):
        parts = [part.strip() for part in value.split("@")]
        complex_code = parts[0]
        establishment_codes: List[str] = []
        requires_establishment = False
        if len(parts) > 1 and parts[1]:
            establishment_codes = [code.strip() for code in parts[1].split(",") if code.strip()]
        if len(parts) > 2:
            requires_establishment = parts[2].upper() == "Y"
        complexes.append(
            CourtComplex(
                code=complex_code,
                name=label,
                requires_establishment=requires_establishment,
                establishment_codes=establishment_codes,
            )
        )
    return complexes


def _parse_court_rooms(html: str) -> List[CourtRoom]:
    if not html:
        return []
    soup = BeautifulSoup(f"<select>{html}</select>", "html.parser")
    courts: List[CourtRoom] = []
    current_group: Optional[str] = None
    for option in soup.find_all("option"):
        value = (option.get("value") or "").strip()
        label = option.get_text(strip=True)
        if not value:
            continue
        if option.has_attr("disabled") or value.upper() == "D":
            current_group = label
            continue
        if label.lower().startswith("select"):
            continue
        est_code, court_number = value.split("^", 1) if "^" in value else ("", value)
        prefix = f"{current_group} · " if current_group else ""
        courts.append(
            CourtRoom(
                value=value,
                label=f"{prefix}{label}",
                establishment_code=est_code,
                court_number=court_number,
            )
        )
    return courts


def _build_absolute_url(path: str) -> str:
    if not path:
        return ""
    path = path.strip()
    parsed = urlparse(path)
    if parsed.scheme and parsed.netloc:
        return path
    if path.startswith(BASE_PATH):
        return f"{BASE_HOST}{path}"
    if path.startswith("/"):
        return f"{BASE_HOST}{path}"
    return f"{BASE_URL}/{path.lstrip('/')}"


def _format_date_for_portal(target_date: date) -> str:
    return target_date.strftime("%d-%m-%Y")


def _compute_selprevdays(target_date: date) -> int:
    today = datetime.today().date()
    if target_date < today:
        return 1
    return 0


@dataclass
class BulkDownloadState:
    key: Tuple[str, str, str]
    queue: List[CourtRoom]
    total: int


class EcourtsSession:
    def __init__(self) -> None:
        self.client = httpx.AsyncClient(
            base_url=BASE_HOST,
            headers={
                "User-Agent": USER_AGENT,
                "Referer": f"{BASE_URL}/?p=cause_list/",
                "Origin": BASE_HOST,
            },
            timeout=REQUEST_TIMEOUT,
        )
        self.app_token: str = ""
        self.states: List[State] = []
        self._lock = asyncio.Lock()
        self._captcha_src: Optional[str] = None
        self._bulk_state: Optional[BulkDownloadState] = None

    async def close(self) -> None:
        await self.client.aclose()

    async def bootstrap(self) -> None:
        response = await self.client.get(f"{BASE_PATH}/?p=cause_list/")
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        self.states = _parse_states(soup)
        self._update_captcha_from_markup(soup)

    async def fetch_captcha(self, refresh: bool = False) -> CaptchaPayload:
        if refresh or not self._captcha_src:
            random_token = uuid.uuid4().hex
            self._captcha_src = f"{BASE_PATH}/vendor/securimage/securimage_show.php?{random_token}"

        response = await self.client.get(self._captcha_src)
        response.raise_for_status()
        mime = response.headers.get("content-type", "image/png").split(";", 1)[0]
        return CaptchaPayload(image=_data_uri(response.content, mime))

    async def fetch_districts(self, state_code: str) -> List[District]:
        payload = {"state_code": state_code}
        result = await self._post("casestatus/fillDistrict", payload)
        districts = [
            District(code=value, name=label) for value, label in _parse_select_options(result.get("dist_list", ""))
        ]
        return districts

    async def fetch_complexes(self, state_code: str, district_code: str) -> List[CourtComplex]:
        payload = {"state_code": state_code, "dist_code": district_code}
        result = await self._post("casestatus/fillcomplex", payload)
        return _parse_complex_options(result.get("complex_list", ""))

    async def fetch_establishments(
        self,
        state_code: str,
        district_code: str,
        court_complex_code: str,
    ) -> List[Establishment]:
        payload = {
            "state_code": state_code,
            "dist_code": district_code,
            "court_complex_code": court_complex_code,
        }
        result = await self._post("casestatus/fillCourtEstablishment", payload)
        return [
            Establishment(code=value, name=label)
            for value, label in _parse_select_options(result.get("establishment_list", ""))
        ]

    async def fetch_courts(
        self,
        state_code: str,
        district_code: str,
        court_complex_code: str,
        establishment_code: Optional[str],
    ) -> List[CourtRoom]:
        payload: Dict[str, Any] = {
            "state_code": state_code,
            "dist_code": district_code,
            "court_complex_code": court_complex_code,
            "est_code": establishment_code or "",
            "search_act": "",
        }
        result = await self._post("cause_list/fillCauseList", payload)
        return _parse_court_rooms(result.get("cause_list", ""))

    async def submit_cause_list(self, request: CauseListRequest) -> CauseListResponse:
        if self._bulk_state and self._bulk_state.key != (
            request.state_code,
            request.district_code,
            request.court_complex_code,
        ):
            # Reset bulk state if the context changed
            self._bulk_state = None

        if request.include_all_courts:
            return await self._submit_bulk_cause_lists(request)
        return await self._submit_single_cause_list(request)

    async def _submit_single_cause_list(self, request: CauseListRequest) -> CauseListResponse:
        est_code, _ = self._split_court_value(request.court_value)
        payload = {
            "CL_court_no": request.court_value,
            "causelist_date": _format_date_for_portal(request.cause_list_date),
            "cause_list_captcha_code": request.captcha_code,
            "court_name_txt": request.court_name,
            "state_code": request.state_code,
            "dist_code": request.district_code,
            "court_complex_code": request.court_complex_code,
            "est_code": est_code or request.establishment_code or "",
            "cicri": request.list_type,
            "selprevdays": _compute_selprevdays(request.cause_list_date),
        }

        result = await self._post("cause_list/submitCauseList", payload)
        self._update_captcha_from_markup(result.get("div_captcha", ""))
        captcha = await self.fetch_captcha()

        status = int(result.get("status", 0))
        if status != 1:
            message = result.get("errormsg") or "Unable to fetch cause list."
            return CauseListResponse(
                success=False,
                message=message,
                pdf_links=[],
                html=None,
                captcha=captcha,
                processed_courts=0,
                total_courts=1,
                failed_courts=[request.court_name],
            )

        case_html = result.get("case_data") or ""
        pdf_links = await self._collect_pdf_links(case_html)
        return CauseListResponse(
            success=True,
            message=None,
            pdf_links=pdf_links,
            html=case_html,
            captcha=captcha,
            processed_courts=1,
            total_courts=1,
            failed_courts=[],
        )

    async def _submit_bulk_cause_lists(self, request: CauseListRequest) -> CauseListResponse:
        key = (request.state_code, request.district_code, request.court_complex_code)
        if not self._bulk_state or self._bulk_state.key != key:
            courts = await self.fetch_courts(
                request.state_code,
                request.district_code,
                request.court_complex_code,
                request.establishment_code,
            )
            if not courts:
                captcha = await self.fetch_captcha(refresh=True)
                return CauseListResponse(
                    success=False,
                    message="No courts were returned for the selected complex.",
                    pdf_links=[],
                    html=None,
                    captcha=captcha,
                    processed_courts=0,
                    total_courts=0,
                    failed_courts=[],
                )
            self._bulk_state = BulkDownloadState(key=key, queue=courts, total=len(courts))

        target_court = self._bulk_state.queue.pop(0)
        single_request = request.copy(update={"court_value": target_court.value, "court_name": target_court.label})
        result = await self._submit_single_cause_list(single_request)

        if result.success:
            message = (
                f"Fetched {self._bulk_state.total - len(self._bulk_state.queue)}/{self._bulk_state.total} "
                "courts. Enter the next captcha to continue."
            )
            result.message = message
        else:
            # Failed – push the court back to the queue
            self._bulk_state.queue.insert(0, target_court)

        result.processed_courts = self._bulk_state.total - len(self._bulk_state.queue)
        result.total_courts = self._bulk_state.total
        result.failed_courts = [court.label for court in self._bulk_state.queue]

        if not self._bulk_state.queue:
            # Finished the batch
            self._bulk_state = None
            if result.success:
                result.message = (
                    "Successfully downloaded cause lists for all courts in this complex."
                )

        return result

    async def _collect_pdf_links(self, case_html: str) -> List[PdfLink]:
        if not case_html:
            return []

        soup = BeautifulSoup(case_html, "html.parser")
        links: List[PdfLink] = []
        seen: set[str] = set()
        resolved_cache: Dict[str, Optional[str]] = {}

        def append_url(url: str, title: str) -> None:
            absolute = _build_absolute_url(url)
            if not absolute or absolute in seen:
                return
            seen.add(absolute)
            links.append(PdfLink(title=title or "Download PDF", url=absolute))

        async def resolve_and_append(endpoint: str, title: str) -> None:
            endpoint_key = endpoint.strip()
            if not endpoint_key:
                return
            if endpoint_key not in resolved_cache:
                resolved_cache[endpoint_key] = await self._resolve_display_pdf(endpoint_key)
            resolved = resolved_cache.get(endpoint_key)
            if resolved:
                append_url(resolved, title)

        async def handle_function_call(arguments: str, title: str) -> None:
            params = [value.strip() for value in re.findall(r"'([^']*)'", arguments) if value.strip()]
            if not params:
                return
            direct_candidate = next((param for param in params if ".pdf" in param.lower()), None)
            if direct_candidate:
                append_url(direct_candidate, title)
                return
            endpoint_candidate = next(
                (param for param in params if "/" in param or "?" in param),
                params[0],
            )
            await resolve_and_append(endpoint_candidate, title)

        interactive_tags = soup.find_all(["a", "button", "span", "div"])
        for tag in interactive_tags:
            text = tag.get_text(strip=True) or "Download PDF"
            candidates: List[str] = []
            for attr in ("href", "data-href", "data-url", "data-link"):
                value = (tag.get(attr) or "").strip()
                if value:
                    candidates.append(value)

            for candidate in candidates:
                if ".pdf" in candidate.lower():
                    append_url(candidate, text)

            onclick = tag.get("onclick") or ""
            if onclick:
                for _, args in re.findall(
                    r"(displayPdf|downloadCauseList)\(([^)]*)\)",
                    onclick,
                ):
                    await handle_function_call(args, text)

        for _, args in re.findall(
            r"(displayPdf|downloadCauseList)\(([^)]*)\)", case_html
        ):
            await handle_function_call(args, "Download PDF")

        for match in re.findall(r"(https?://[^\s'\"()]+\.pdf)", case_html, flags=re.IGNORECASE):
            append_url(match, "Download PDF")

        return links

    async def _resolve_display_pdf(self, endpoint: str) -> Optional[str]:
        endpoint = (endpoint or "").strip()
        if not endpoint:
            return None
        try:
            result = await self._post(endpoint, {})
        except Exception:
            return None

        order = result.get("order") or result.get("file_path") or result.get("filePath")
        if not order:
            return None
        absolute = _build_absolute_url(order)
        return absolute or None

    async def _post(self, endpoint: str, data: Dict[str, Any]) -> Dict[str, Any]:
        payload = dict(data)
        payload["ajax_req"] = "true"
        if self.app_token:
            payload["app_token"] = self.app_token

        async with self._lock:
            response = await self.client.post(f"{BASE_PATH}/?p={endpoint}", data=payload)
            response.raise_for_status()
            result = response.json()
            token = result.get("app_token")
            if token:
                self.app_token = token
            return result

    def _update_captcha_from_markup(self, markup: Any) -> None:
        if not markup:
            return
        soup = markup if isinstance(markup, BeautifulSoup) else BeautifulSoup(str(markup), "html.parser")
        img = soup.find("img", {"id": "captcha_image"})
        if not img:
            return
        src = _normalise_src(img.get("src", ""))
        if src:
            self._captcha_src = src

    @staticmethod
    def _split_court_value(value: str) -> Tuple[str, str]:
        if "^" in value:
            return tuple(value.split("^", 1))  # type: ignore[return-value]
        return "", value


class SessionManager:
    def __init__(self) -> None:
        self._sessions: Dict[str, EcourtsSession] = {}
        self._lock = asyncio.Lock()

    async def create_session(self) -> Tuple[str, EcourtsSession, CaptchaPayload]:
        session = EcourtsSession()
        try:
            await session.bootstrap()
            captcha = await session.fetch_captcha()
        except Exception:
            await session.close()
            raise

        session_id = uuid.uuid4().hex
        async with self._lock:
            self._sessions[session_id] = session
        return session_id, session, captcha

    async def get_session(self, session_id: str) -> EcourtsSession:
        async with self._lock:
            session = self._sessions.get(session_id)
        if not session:
            raise KeyError("Session not found")
        return session

    async def refresh_captcha(self, session_id: str) -> CaptchaPayload:
        session = await self.get_session(session_id)
        return await session.fetch_captcha(refresh=True)

    async def close(self) -> None:
        async with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        await asyncio.gather(*(session.close() for session in sessions), return_exceptions=True)
