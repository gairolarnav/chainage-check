from typing import Annotated, Literal, Self
from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1)]
Metre = Annotated[int, Field(ge=0)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]

class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class PDF(Record):
    kind: Literal["pdf"]
    page: Annotated[int, Field(ge=1)]
    detail: Text  # Table/row, clause, drawing sheet or identifiable callout
    bbox: tuple[float, float, float, float] | None = None

    @model_validator(mode="after")
    def ordered_box(self) -> Self:
        if self.bbox is not None:
            x0, y0, x1, y1 = self.bbox
            if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                raise ValueError("Expected normalized top-left-origin coordinates")
        return self

class Excel(Record):
    kind: Literal["xlsx"]
    sheet: Text
    cells: Annotated[str, Field(pattern=r"^[A-Z]{1,3}[1-9][0-9]*(:[A-Z]{1,3}[1-9][0-9]*)?$")]

class Evidence(Record):
    file: Text  # Relative to sample root
    sha256: Digest
    revision: Text | None = None
    locator: Annotated[PDF | Excel, Field(discriminator="kind")]
    field: Text
    raw_value: Text
    unit: Text | None = None
    method: Literal["vector", "ocr", "workbook", "visual_review"]
    read_quality: Literal["verified", "clear", "uncertain"]

class Chainage(Record):
    project: Text
    alignment: Literal["existing", "design", "unknown"]
    side: Literal["LHS", "RHS", "both", "centre", "unspecified"]
    kind: Literal["point", "interval"]
    start_m: Metre
    end_m: Metre | None = None
    source: Evidence

    @model_validator(mode="after")
    def valid_extent(self) -> Self:
        if self.kind == "point" and self.end_m is not None:
            raise ValueError("A point has only start_m")
        if self.kind == "interval" and (self.end_m is None or self.end_m <= self.start_m):
            raise ValueError("An interval needs a strictly later end_m")
        return self

class Finding(Record):
    id: Text  # Stable key derived from versioned rule and source assertions
    rule: Text
    rule_version: Text
    module: Literal["location", "drawings", "totals_and_citations"]
    location: Chainage | None = None  # Totals and circulars may be project-wide
    status: Literal["discrepancy", "unresolved"]
    severity: Literal["Critical", "Major", "Minor", "Advisory"] | None = None
    title: Text
    evidence: Annotated[list[Evidence], Field(min_length=1)]
    comparison: Text  # Include actual operands, units and any derived result
    requirement: Evidence | None = None
    suggested_action: Text
    review_state: Literal["pending"] = "pending"

    @model_validator(mode="after")
    def supported_comparison(self) -> Self:
        if self.status == "discrepancy":
            if self.severity is None or len(self.evidence) < 2:
                raise ValueError("A discrepancy requires severity and two evidence entries")
            if any(e.read_quality == "uncertain" for e in self.evidence):
                raise ValueError("Route uncertain operands to unresolved review")
        return self

def share_alignment(left: Chainage, right: Chainage) -> bool:
    """Eligibility for a direct spatial comparison before checking side and extent."""
    return (
        left.project == right.project
        and left.alignment != "unknown"
        and left.alignment == right.alignment
    )


def contains_point(location: Chainage, point: Chainage, *, corridor_end_m: int) -> bool:
    """Look up a point on the same alignment. An unspecified query side searches all sides."""
    if point.kind != "point":
        raise ValueError("Point lookup requires a point chainage")
    if not share_alignment(location, point) or point.start_m > corridor_end_m:
        return False
    if point.side != "unspecified" and location.side != point.side:
        if location.side != "both" or point.side not in ("LHS", "RHS"):
            return False
    if location.kind == "point":
        return location.start_m == point.start_m
    if point.start_m == corridor_end_m:
        return location.end_m == corridor_end_m
    return location.start_m <= point.start_m < location.end_m
