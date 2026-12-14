from dataclasses import dataclass, field

import httpx
import pytest

from primepay.client import Client

BASE_URL = "https://api.primepay.test"
SECRET_KEY = "sk_test_123"


@dataclass
class Call:
    method: str
    url: str
    params: dict | None = None
    json: dict | None = None
    headers: dict = field(default_factory=dict)


class FakeResponse:
    def __init__(self, payload, status_code: int = 200, headers: dict | None = None, text: str | None = None):
        self._payload = payload
        self.status_code = status_code
        self.headers = httpx.Headers(headers or {})
        self.text = text if text is not None else repr(payload)

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class FakeHttp:
    """Stands in for httpx.get / httpx.post and records every request."""

    def __init__(self):
        self.calls: list[Call] = []
        self.payload = {"data": {}}
        self.status_code = 200
        self.headers: dict = {}
        self.text: str | None = None

    def respond(self, payload, status_code: int = 200, headers: dict | None = None, text: str | None = None):
        self.payload = payload
        self.status_code = status_code
        self.headers = headers or {}
        self.text = text

    def _response(self) -> FakeResponse:
        return FakeResponse(self.payload, self.status_code, self.headers, self.text)

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(Call("GET", url, params=params, headers=headers or {}))
        return self._response()

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append(Call("POST", url, json=json, headers=headers or {}))
        return self._response()

    @property
    def last(self) -> Call:
        return self.calls[-1]


@pytest.fixture
def http(monkeypatch) -> FakeHttp:
    fake = FakeHttp()
    monkeypatch.setattr(httpx, "get", fake.get)
    monkeypatch.setattr(httpx, "post", fake.post)
    return fake


@pytest.fixture
def client() -> Client:
    return Client(base_url=BASE_URL + "/", secret_key=SECRET_KEY)
