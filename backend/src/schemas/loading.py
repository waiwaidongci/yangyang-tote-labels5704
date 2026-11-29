from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.domain.contract import TAG, Measurement


class TruckInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=3, max_length=120, pattern=r"^[^/\\]+$")


class TruckItem(BaseModel):
    id: UUID
    name: str
    scan_version: int
    created_at: datetime


class PlanRef(BaseModel):
    id: UUID
    scan_version: int
    stale: bool


class TruckDetail(TruckItem):
    scanned_boxes: int
    loaded_boxes: int
    current_plan: PlanRef | None


class ScanEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    box: str = Field(min_length=1, max_length=48, pattern=TAG)
    code: str = Field(min_length=1, max_length=48, pattern=TAG)
    measurement: Measurement


class ScanRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    box: str = Field(min_length=1, max_length=48, pattern=TAG)
    code: str = Field(min_length=1, max_length=48, pattern=TAG)


class ScanBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scans: list[ScanEntry] = Field(default_factory=list, max_length=500)
    retract: list[ScanRef] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def non_empty(self):
        if not self.scans and not self.retract:
            raise ValueError("Provide at least one scan or retraction.")
        return self


class ScanResult(BaseModel):
    truck_id: UUID
    scan_version: int
    upserted: int
    retracted: int


class Assignment(BaseModel):
    box: str
    disposition: str
    code: str | None
    risk: float | None


class PlanDetail(BaseModel):
    id: UUID
    truck_id: UUID
    run_id: UUID
    scan_version: int
    kept: int
    reprints: int
    loaded: int
    total_risk: float
    stale: bool
    assignments: list[Assignment]
    created_at: datetime


class LoadInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    box: str = Field(min_length=1, max_length=48, pattern=TAG)
    plan_id: UUID
    receipt_key: str = Field(min_length=1, max_length=96)


class LoadReceipt(BaseModel):
    truck_id: UUID
    box: str
    code: str
    risk: float
    plan_id: UUID
    scan_version: int
    receipt_key: str
    loaded_at: datetime
    replayed: bool = False


class CurrentSlot(BaseModel):
    plan_id: UUID
    scan_version: int
    stale: bool
    disposition: str
    code: str | None
    risk: float | None


class BoxView(BaseModel):
    truck_id: UUID
    box: str
    loaded: LoadReceipt | None
    current: CurrentSlot | None
