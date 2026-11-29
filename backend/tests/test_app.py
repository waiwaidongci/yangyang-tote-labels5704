"""Route wiring and auth guards for the truck loading API."""
from fastapi.testclient import TestClient

from src.app import app


client = TestClient(app)


def test_loading_routes_require_auth():
    assert client.get("/api/trucks").status_code == 401
    assert client.post("/api/trucks", json={"name": "tour-truck-01"}).status_code == 401
    assert client.post("/api/trucks/00000000-0000-0000-0000-000000000000/scans",
                       json={"scans": []}).status_code == 401


def test_openapi_lists_loading_routes():
    paths = client.get("/openapi.json").json()["paths"]
    for suffix in ("/api/trucks", "/api/trucks/{truck_id}/scans", "/api/trucks/{truck_id}/plans",
                   "/api/trucks/{truck_id}/plans/current", "/api/trucks/{truck_id}/loads",
                   "/api/trucks/{truck_id}/boxes/{box}"):
        assert suffix in paths


def test_workflow_describes_loading_rules():
    payload = client.get("/api/workflow").json()
    assert payload["loading"]["resource"] == "/api/trucks"
    assert len(payload["loading"]["rules"]) == 5
