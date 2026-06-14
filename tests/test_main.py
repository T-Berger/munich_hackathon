"""Test suite for main.py FastAPI endpoints."""
import pytest
from httpx import AsyncClient, ASGITransport
import uuid
from main import app
from db.database import DraftStore, draft_store

@pytest.fixture
async def async_client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client

@pytest.mark.asyncio
async def test_get_brands(async_client):
    response = await async_client.get("/api/brands")
    assert response.status_code == 200
    assert "default" in response.json()

@pytest.mark.asyncio
async def test_create_brand(async_client):
    # Mocking admin token payload internally by verify_token logic
    payload = {"id": f"test_{uuid.uuid4().hex[:6]}", "name": "Test Brand", "system_prompt": "Test"}
    response = await async_client.post("/api/brands", json=payload)
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

@pytest.mark.asyncio
async def test_list_drafts(async_client):
    response = await async_client.get("/api/drafts")
    assert response.status_code == 200
    assert isinstance(response.json(), list)
