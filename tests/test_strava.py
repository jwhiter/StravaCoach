from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient


def _auth_headers(client: TestClient, email: str = "strava_user@example.com") -> dict[str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "strongpassword123"},
    )
    login = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "strongpassword123"},
    )
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_strava_connect_callback_and_sync(client: TestClient) -> None:
    headers = _auth_headers(client)

    # Disconnected initially
    status_resp = client.get("/api/v1/strava/status", headers=headers)
    assert status_resp.status_code == 200
    assert status_resp.json()["connected"] is False

    # Get authorize URL & state
    connect_resp = client.get("/api/v1/strava/connect", headers=headers)
    assert connect_resp.status_code == 200
    auth_url = connect_resp.json()["authorize_url"]
    state = auth_url.split("state=")[1].split("&")[0]

    future_ts = int((datetime.now(UTC) + timedelta(hours=6)).timestamp())
    mock_token_payload = {
        "access_token": "secret_access",
        "refresh_token": "secret_refresh",
        "expires_at": future_ts,
        "athlete": {"id": 998877},
    }

    with patch("app.api.v1.strava.exchange_code_for_tokens", return_value=mock_token_payload):
        cb_resp = client.get(f"/api/v1/strava/callback?code=abc&state={state}&scope=activity:read_all")
    assert cb_resp.status_code == 200
    assert cb_resp.json()["connected"] is True
    assert cb_resp.json()["strava_athlete_id"] == 998877
    assert "access_token" not in cb_resp.json()

    # Sync activities (with duplicate prevention)
    sample_activity = {
        "id": 123456789,
        "name": "Morning Run",
        "sport_type": "Run",
        "start_date": "2026-12-10T07:00:00Z",
        "distance": 10000.0,
        "moving_time": 2700,
        "elapsed_time": 2750,
        "total_elevation_gain": 50.0,
        "average_speed": 3.7,
        "average_heartrate": 152.0,
    }
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [sample_activity]

    with patch("app.services.strava_service.httpx.Client") as mock_client_cls:
        mock_client_cls.return_value.__enter__.return_value.get.return_value = mock_resp
        sync_1 = client.post("/api/v1/strava/sync", headers=headers)
        assert sync_1.status_code == 200
        assert sync_1.json()["imported_count"] == 1
        assert sync_1.json()["updated_count"] == 0

        # Second sync with same activity updates instead of duplicating
        sync_2 = client.post("/api/v1/strava/sync?full_history=true", headers=headers)
        assert sync_2.status_code == 200
        assert sync_2.json()["imported_count"] == 0
        assert sync_2.json()["updated_count"] == 1

    acts = client.get("/api/v1/strava/activities", headers=headers)
    assert acts.status_code == 200
    assert len(acts.json()) == 1
    assert acts.json()[0]["name"] == "Morning Run"
