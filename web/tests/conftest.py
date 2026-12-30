# Shared test setup for the web tier. Tests never call AWS or the network:
# - settings are fake values, set before the app is imported;
# - the ALB key endpoint is replaced by a fake that returns a test public key;
# - the API is replaced by a fake, reached through a fake internal ALB that
#   drops x-amzn-oidc-* headers (what the real one did on 2026-12-12).
import json
import os
import time

os.environ.setdefault("AWS_REGION", "ca-central-1")
os.environ.setdefault("API_BASE_URL", "http://api.internal")
os.environ.setdefault("COGNITO_DOMAIN", "https://test-domain.auth.ca-central-1.amazoncognito.com")
os.environ.setdefault("CLIENT_ID", "test-client")
os.environ.setdefault("LOGOUT_URL", "https://dev.example.com/signed-out")
os.environ.setdefault(
    "EXPECTED_ALB_ARN",
    "arn:aws:elasticloadbalancing:ca-central-1:111111111111:loadbalancer/app/test-web/abc",
)

import httpx  # noqa: E402
import jwt  # noqa: E402
import pytest  # noqa: E402
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402

KID = "11111111-1111-1111-1111-111111111111"
SIGNING_KEY = ec.generate_private_key(ec.SECP256R1())
PUBLIC_PEM = SIGNING_KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
).decode()

COURSE = {"course_id": "c-net-101", "title": "VPC Basics", "category": "Networking", "lessons": []}


class FakeApi:
    """Stands in for the API behind the internal ALB. Records what it received."""

    def __init__(self):
        self.mode = "ok"        # ok | 401 | 500 | timeout
        self.received = []      # (path, identity header) per call
        self.enrollments = []   # what GET /me/enrollments returns; tests set it
        self.roles = ["learner"]  # what GET /me returns as roles; tests set it
        self.assign_answer = (201, {"enrollment_id": 1})  # POST /enrollments status and body
        self.assigned = []        # JSON bodies POSTed to /enrollments

    def __call__(self, request):
        # The fake internal ALB drops x-amzn-oidc-* headers on the way through.
        headers = {k.lower(): v for k, v in request.headers.items()
                   if not k.lower().startswith("x-amzn-oidc-")}
        self.received.append((request.url.path, headers.get("x-curio-identity")))
        if self.mode == "timeout":
            raise httpx.ConnectTimeout("timed out", request=request)
        if self.mode in ("401", "500"):
            return httpx.Response(int(self.mode))
        if not headers.get("x-curio-identity"):
            return httpx.Response(401)
        if request.url.path == "/courses":
            return httpx.Response(200, json=[COURSE] if request.url.params.get("category") == "Networking" else [])
        if request.url.path == "/courses/c-net-101":
            return httpx.Response(200, json=COURSE)
        if request.url.path == "/enrollments" and request.method == "POST":
            self.assigned.append(json.loads(request.content))
            status, body = self.assign_answer
            return httpx.Response(status, json=body)
        if request.url.path == "/me":
            return httpx.Response(200, json={"sub": "user-1", "roles": self.roles})
        if request.url.path == "/me/enrollments":
            return httpx.Response(200, json=self.enrollments)
        return httpx.Response(404)


@pytest.fixture
def fake_api():
    return FakeApi()


@pytest.fixture(autouse=True)
def fake_network(monkeypatch, fake_api):
    def keys(request):
        if request.url.path == f"/{KID}":
            return httpx.Response(200, text=PUBLIC_PEM)
        return httpx.Response(404)

    monkeypatch.setattr(main, "keys_http", httpx.Client(transport=httpx.MockTransport(keys)))
    monkeypatch.setattr(main, "_alb_keys", {})
    monkeypatch.setattr(main, "api", httpx.Client(base_url="http://api.internal",
                                                  transport=httpx.MockTransport(fake_api)))


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.fixture
def make_token():
    def _make(claims=None, key=SIGNING_KEY, **header):
        h = {"kid": KID, "signer": main.ALB_ARN, "client": main.CLIENT_ID, "exp": int(time.time()) + 60}
        h.update(header)
        c = claims if claims is not None else {"sub": "user-1", "username": "test-learner", "given_name": "Lea"}
        return jwt.encode(c, key, algorithm="ES256", headers=h)
    return _make


@pytest.fixture
def signed_in(make_token):
    """Headers the PUBLIC ALB adds after sign-in."""
    def _signed_in(**kwargs):
        return {"x-amzn-oidc-data": make_token(**kwargs)}
    return _signed_in
