from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from src.cache import write_allowed
from src.enums import Role
from src.errors import Problem
from src.principal import current_user, require
from src.schemas.loading import (
    BoxView, LoadInput, LoadReceipt, PlanDetail, ScanBatch, ScanResult, TruckDetail, TruckInput, TruckItem,
)
from src.services import loading


router = APIRouter(prefix="/trucks", tags=["Truck loading"])


@router.post("", response_model=TruckItem, status_code=201)
def create(data: TruckInput, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"truck:{user['id']}", 12):
        raise Problem(429, "truck_limited", "Truck quota reached.")
    return loading.create_truck(data, user["id"])


@router.get("", response_model=list[TruckItem])
def list_trucks(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return loading.list_trucks(limit, offset)


@router.get("/{truck_id}", response_model=TruckDetail)
def inspect(truck_id: UUID, _user=Depends(current_user)):
    return loading.detail(truck_id)


@router.post("/{truck_id}/scans", response_model=ScanResult)
def scan(truck_id: UUID, data: ScanBatch, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"scan:{user['id']}", 30):
        raise Problem(429, "scan_limited", "Scan quota reached.")
    return loading.confirm_scans(truck_id, data, user["id"])


@router.post("/{truck_id}/plans", response_model=PlanDetail, status_code=201)
def plan(truck_id: UUID, response: Response, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"plan:{user['id']}", 30):
        raise Problem(429, "plan_limited", "Plan quota reached.")
    view, created = loading.compute_plan(truck_id, user["id"])
    if not created:
        response.status_code = 200
    return view


@router.get("/{truck_id}/plans/current", response_model=PlanDetail)
def current(truck_id: UUID, _user=Depends(current_user)):
    return loading.current_plan(truck_id)


@router.get("/{truck_id}/plans/{plan_id}", response_model=PlanDetail)
def plan_detail(truck_id: UUID, plan_id: UUID, _user=Depends(current_user)):
    return loading.plan_detail(truck_id, plan_id)


@router.post("/{truck_id}/loads", response_model=LoadReceipt, status_code=201)
def load(truck_id: UUID, data: LoadInput, response: Response, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"load:{user['id']}", 60):
        raise Problem(429, "load_limited", "Load quota reached.")
    receipt, created = loading.confirm_load(truck_id, data, user["id"])
    if not created:
        response.status_code = 200
    return receipt


@router.get("/{truck_id}/loads", response_model=list[LoadReceipt])
def receipts(
    truck_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return loading.list_loads(truck_id, limit, offset)


@router.get("/{truck_id}/boxes/{box}", response_model=BoxView)
def box(truck_id: UUID, box: str, _user=Depends(current_user)):
    return loading.box_view(truck_id, box)
