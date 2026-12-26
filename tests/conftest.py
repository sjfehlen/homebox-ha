"""A Home Assistant instance talking to a real, throwaway Homebox.

Download a Homebox release binary (0.27 or later) and point the tests at it:

    HOMEBOX_BIN=/path/to/homebox pytest
"""

import os
import secrets
import socket
import subprocess
import time
import uuid

import httpx
import pytest_socket
import pytest

BINARY = os.environ.get("HOMEBOX_BIN")

if not BINARY:
    collect_ignore_glob = ["test_*.py"]


@pytest.fixture(autouse=True)
def _enable(enable_custom_integrations, socket_enabled):
    yield


@pytest.fixture(scope="session")
def homebox_url(tmp_path_factory):
    pytest_socket.enable_socket()  # this runs before the per-test fixtures
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    data = tmp_path_factory.mktemp("homebox")
    process = subprocess.Popen(
        [BINARY],
        cwd=data,
        env={
            "HBOX_WEB_HOST": "127.0.0.1",
            "HBOX_WEB_PORT": str(port),
            "HBOX_AUTH_API_KEY_PEPPER": secrets.token_urlsafe(48),
            "HBOX_OPTIONS_ALLOW_ANALYTICS": "false",
            "HBOX_AUTH_RATE_LIMIT_ENABLED": "false",
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(f"{url}/api/v1/status").raise_for_status()
            break
        except httpx.HTTPError:
            time.sleep(0.2)
    yield url
    process.terminate()
    process.wait(10)


class Server:
    """A fresh user, so each test gets its own collection."""

    def __init__(self, url):
        self.url = url
        email = f"{uuid.uuid4().hex[:10]}@example.com"
        password = secrets.token_urlsafe(16)
        self.api = httpx.Client(base_url=f"{url}/api/v1", timeout=30)
        self.api.post(
            "/users/register",
            json={"name": "Test", "email": email, "password": password, "token": ""},
        ).raise_for_status()
        login = self.api.post(
            "/users/login", json={"username": email, "password": password}
        )
        login.raise_for_status()
        self.api.headers["Authorization"] = login.json()["token"]
        key = self.api.post("/users/self/api-keys", json={"name": "test"})
        key.raise_for_status()
        self.key, self.key_id = key.json()["token"], key.json()["id"]

    def get(self, path, **params):
        response = self.api.get(path, params=params)
        response.raise_for_status()
        return response.json()

    def revoke(self):
        self.api.delete(f"/users/self/api-keys/{self.key_id}").raise_for_status()


@pytest.fixture
async def server(hass, homebox_url):
    return await hass.async_add_executor_job(Server, homebox_url)


@pytest.fixture
def mock_bluetooth_adapters():
    """Nothing here uses Bluetooth, and the plugin's mock lags habluetooth."""
    yield
