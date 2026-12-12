from fastapi.testclient import TestClient


def test_health_and_readiness(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready"}


def test_register_login_and_me(client: TestClient) -> None:
    register_resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Runner@Example.com",
            "password": "strongpassword123",
            "full_name": "Test Runner",
        },
    )
    assert register_resp.status_code == 201
    user_data = register_resp.json()
    assert user_data["email"] == "runner@example.com"
    assert user_data["full_name"] == "Test Runner"
    assert "hashed_password" not in user_data

    # Duplicate email should fail with 409
    dup_resp = client.post(
        "/api/v1/auth/register",
        json={"email": "runner@example.com", "password": "strongpassword123"},
    )
    assert dup_resp.status_code == 409

    # Login
    login_resp = client.post(
        "/api/v1/auth/login",
        data={"username": "runner@example.com", "password": "strongpassword123"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    # /me with valid token
    me_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "runner@example.com"

    # /me without token
    unauth_resp = client.get("/api/v1/auth/me")
    assert unauth_resp.status_code == 401
