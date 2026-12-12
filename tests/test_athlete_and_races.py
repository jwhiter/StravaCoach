from datetime import date, timedelta

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, email: str = "athlete@example.com") -> dict[str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "strongpassword123"},
    )
    login = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "strongpassword123"},
    )
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_athlete_profile_get_and_update(client: TestClient) -> None:
    headers = _auth_headers(client)

    get_resp = client.get("/api/v1/athlete/profile", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["age"] is None

    update_resp = client.put(
        "/api/v1/athlete/profile",
        headers=headers,
        json={
            "age": 32,
            "experience_level": "intermediate",
            "weekly_availability_hours": 6.5,
            "preferred_training_days": ["Tuesday", "Thursday", "Saturday", "Sunday"],
            "preferred_rest_days": ["Monday", "Friday"],
        },
    )
    assert update_resp.status_code == 200
    data = update_resp.json()
    assert data["age"] == 32
    assert data["weekly_availability_hours"] == 6.5


def test_race_crud_and_user_isolation(client: TestClient) -> None:
    headers_a = _auth_headers(client, "runner_a@example.com")
    headers_b = _auth_headers(client, "runner_b@example.com")

    race_date = (date.today() + timedelta(days=100)).isoformat()
    create_resp = client.post(
        "/api/v1/races",
        headers=headers_a,
        json={
            "name": "City Marathon",
            "distance_meters": 42195,
            "race_date": race_date,
            "race_type": "marathon",
            "priority": "A",
        },
    )
    assert create_resp.status_code == 201
    race = create_resp.json()
    assert race["is_preparation_sufficient"] is True

    # User B cannot access User A's race
    other_resp = client.get(f"/api/v1/races/{race['id']}", headers=headers_b)
    assert other_resp.status_code == 404

    # Delete race
    del_resp = client.delete(f"/api/v1/races/{race['id']}", headers=headers_a)
    assert del_resp.status_code == 204
