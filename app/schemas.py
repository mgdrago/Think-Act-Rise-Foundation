from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, HttpUrl


class State(BaseModel):
    code: str = Field(..., description="Unique code returned by eCourts for the state/UT.")
    name: str = Field(..., description="Display label for the state/UT.")


class District(BaseModel):
    code: str
    name: str


class CourtComplex(BaseModel):
    code: str = Field(..., description="Unique court complex code.")
    name: str
    requires_establishment: bool = Field(
        False, description="Whether an establishment selection is mandatory."
    )
    establishment_codes: List[str] = Field(
        default_factory=list, description="Supported establishment codes when required."
    )


class Establishment(BaseModel):
    code: str
    name: str


class CourtRoom(BaseModel):
    value: str = Field(..., description="Composite value understood by eCourts (est_code^court_no).")
    label: str = Field(..., description="User friendly label describing judge / court.")
    establishment_code: str = Field(..., description="Establishment code extracted from value.")
    court_number: str = Field(..., description="Court number extracted from value.")


class CaptchaPayload(BaseModel):
    image: str = Field(..., description="Captcha image as a data URI (base64 encoded).")
    description: str = Field(
        "Enter the 5 digit code shown in the captcha image.", description="Hint for screen readers."
    )


class SessionBootstrapResponse(BaseModel):
    session_id: str
    states: List[State]
    captcha: CaptchaPayload


class DistrictListResponse(BaseModel):
    districts: List[District]


class CourtComplexListResponse(BaseModel):
    complexes: List[CourtComplex]


class EstablishmentListResponse(BaseModel):
    establishments: List[Establishment]


class CourtRoomListResponse(BaseModel):
    courts: List[CourtRoom]


class CauseListRequest(BaseModel):
    session_id: str = Field(..., description="Identifier returned when the UI session was bootstrapped.")
    state_code: str
    district_code: str
    court_complex_code: str
    establishment_code: Optional[str] = None
    court_value: str = Field(..., description="Selected court identifier (est_code^court_number).")
    court_name: str = Field(..., description="Display text for the selected court.")
    cause_list_date: date = Field(..., description="Date for which the cause list is requested.")
    captcha_code: str = Field(..., min_length=4, max_length=6)
    list_type: str = Field("civ", description="Type of list to fetch: 'civ' or 'cri'.")
    include_all_courts: bool = Field(
        False, description="Attempt to iterate over every court in the complex."
    )


class PdfLink(BaseModel):
    title: str
    url: HttpUrl


class CauseListResponse(BaseModel):
    success: bool
    message: Optional[str] = None
    pdf_links: List[PdfLink] = Field(default_factory=list)
    html: Optional[str] = Field(
        default=None,
        description="HTML snippet returned by the eCourts portal (sanitise before injecting in DOM).",
    )
    captcha: CaptchaPayload
    processed_courts: int = Field(1, description="Number of courts processed in this call.")
    total_courts: int = Field(1, description="Total courts targeted by the request.")
    failed_courts: List[str] = Field(default_factory=list, description="Court identifiers that failed.")


class CaptchaRefreshResponse(BaseModel):
    captcha: CaptchaPayload

