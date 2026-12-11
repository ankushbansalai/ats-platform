import pytest


# ── helpers ──────────────────────────────────────────────────────────────────

async def _register(client, email, password="secret123"):
    return await client.post("/auth/register", json={"email": email, "password": password})


# ── register ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_register(client):
    r = await _register(client, "test@example.com")
    assert r.status_code == 201
    assert "access_token" in r.json()
    assert r.json()["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_register_duplicate(client):
    await _register(client, "dup@example.com")
    r = await _register(client, "dup@example.com")
    assert r.status_code == 409
    assert "already registered" in r.json()["detail"].lower()


@pytest.mark.asyncio
async def test_register_invalid_email(client):
    r = await client.post("/auth/register", json={"email": "not-an-email", "password": "secret"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_register_missing_email(client):
    r = await client.post("/auth/register", json={"password": "secret"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_register_missing_password(client):
    r = await client.post("/auth/register", json={"email": "nopw@example.com"})
    assert r.status_code == 422


# ── login ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_login_success(client):
    await _register(client, "login@example.com")
    r = await client.post("/auth/login", json={"email": "login@example.com", "password": "secret123"})
    assert r.status_code == 200
    assert "access_token" in r.json()


@pytest.mark.asyncio
async def test_login_wrong_password(client):
    await _register(client, "pw@example.com")
    r = await client.post("/auth/login", json={"email": "pw@example.com", "password": "wrong"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_login_nonexistent_user(client):
    r = await client.post("/auth/login", json={"email": "ghost@example.com", "password": "secret"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_login_invalid_email_format(client):
    r = await client.post("/auth/login", json={"email": "not-an-email", "password": "secret"})
    assert r.status_code == 422


# ── token / protected routes ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_protected_route_without_token(client):
    r = await client.get("/jobs/00000000-0000-0000-0000-000000000000")
    assert r.status_code in (401, 403)


@pytest.mark.asyncio
async def test_protected_route_with_invalid_token(client):
    r = await client.get(
        "/jobs/00000000-0000-0000-0000-000000000000",
        headers={"Authorization": "Bearer this.is.garbage"},
    )
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_protected_route_with_valid_token(client):
    r = await _register(client, "valid_token@example.com")
    token = r.json()["access_token"]
    # 404 means auth passed and the resource just wasn't found
    r2 = await client.get(
        "/jobs/00000000-0000-0000-0000-000000000000",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r2.status_code == 404
