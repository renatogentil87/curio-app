# Shared test setup for the API. Tests never call AWS or the network:
# - settings are fake values, set before the app is imported;
# - the ALB key endpoint is replaced by a fake that returns a test public key;
# - the DynamoDB table is replaced by an in-memory fake.
import os
import time

# The app reads these at import time, so set them before importing it.
os.environ.setdefault("AWS_REGION", "ca-central-1")
os.environ.setdefault("AWS_DEFAULT_REGION", "ca-central-1")
os.environ.setdefault("CATALOG_TABLE", "test-catalog")
os.environ.setdefault("CLIENT_ID", "test-client")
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

import app.identity as identity  # noqa: E402
import app.main as main  # noqa: E402

KID = "11111111-1111-1111-1111-111111111111"
SIGNING_KEY = ec.generate_private_key(ec.SECP256R1())
PUBLIC_PEM = SIGNING_KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
).decode()

COURSES = {
    "c-net-101": {"course_id": "c-net-101", "category": "Networking", "title": "VPC Basics"},
    "c-sec-101": {"course_id": "c-sec-101", "category": "Security", "title": "IAM Essentials"},
}


class FakeCatalog:
    """Answers the two queries the API makes, from COURSES."""

    def query(self, **kwargs):
        values = kwargs["KeyConditionExpression"].get_expression()["values"]
        wanted = values[1]
        if kwargs.get("IndexName") == "category":
            return {"Items": [c for c in COURSES.values() if c["category"] == wanted]}
        return {"Items": [COURSES[wanted]] if wanted in COURSES else []}


@pytest.fixture(autouse=True)
def fake_aws(monkeypatch):
    """Replace the key endpoint and the table for every test."""
    def keys(request):
        if request.url.path == f"/{KID}":
            return httpx.Response(200, text=PUBLIC_PEM)
        return httpx.Response(404)

    monkeypatch.setattr(identity, "keys_http", httpx.Client(transport=httpx.MockTransport(keys)))
    monkeypatch.setattr(identity, "_alb_keys", {})
    monkeypatch.setattr(main, "_catalog", FakeCatalog())


@pytest.fixture
def client():
    return TestClient(main.app)


@pytest.fixture
def make_token():
    """Build a token shaped like the ALB's. Override header fields or the signing key."""
    def _make(claims=None, key=SIGNING_KEY, **header):
        h = {
            "kid": KID,
            "signer": identity.ALB_ARN,
            "client": identity.CLIENT_ID,
            "exp": int(time.time()) + 60,
        }
        h.update(header)
        c = claims if claims is not None else {"sub": "user-1", "cognito:groups": ["learner"]}
        return jwt.encode(c, key, algorithm="ES256", headers=h)
    return _make


@pytest.fixture
def auth(make_token):
    """Headers the web tier sends: the signed token in x-curio-identity."""
    def _auth(**kwargs):
        return {identity.IDENTITY_HEADER: make_token(**kwargs)}
    return _auth
