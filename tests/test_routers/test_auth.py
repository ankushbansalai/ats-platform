import pytest


@pytest.mark.asyncio
async def test_register(client):
    r = await client.post("/auth/register", json={"email": "test@example.com", "password": "secret"})
    assert r.status_code == 201
    assert "access_token" in r.json()


@pytest.mark.asyncio
async def test_register_duplicate(client):
    await client.post("/auth/register", json={"email": "dup@example.com", "password": "secret"})
    r = await client.post("/auth/register", json={"email": "dup@example.com", "password": "secret"})
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_login_success(client):
    await client.post("/auth/register", json={"email": "login@example.com", "password": "secret"})
    r = await client.post("/auth/login", json={"email": "login@example.com", "password": "secret"})
    assert r.status_code == 200
    assert "access_token" in r.json()


@pytest.mark.asyncio
async def test_login_wrong_password(client):
    await client.post("/auth/register", json={"email": "pw@example.com", "password": "correct"})
    r = await client.post("/auth/login", json={"email": "pw@example.com", "password": "wrong"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_protected_route_without_token(client):
    r = await client.get("/jobs/00000000-0000-0000-0000-000000000000")
    assert r.status_code in (401, 403)  # HTTPBearer returns 403 when no credentials provided
