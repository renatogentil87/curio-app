import time

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

import app.main as main
from app.db.session import get_session

PROTECTED = ["/me", "/courses/c-net-101", "/courses?category=Networking"]


def test_health_needs_no_identity(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_me_returns_only_sub_and_roles_from_aurora(client, auth):
    # Roles come from users.role, looked up by the verified sub; token groups are ignored.
    session = _with_session([{"role": "manager"}])
    r = client.get("/me", headers=auth(claims={
        "sub": "user-9", "email": "x@example.com", "cognito:groups": ["admin"],
    }))
    assert r.status_code == 200
    assert r.json() == {"sub": "user-9", "roles": ["manager"]}
    assert session.params == {"user_id": "user-9"}


def test_me_without_a_users_row_has_no_roles(client, auth):
    _with_session([])
    assert client.get("/me", headers=auth()).json()["roles"] == []


def test_course_by_id(client, auth):
    r = client.get("/courses/c-net-101", headers=auth())
    assert r.status_code == 200
    assert r.json()["title"] == "VPC Basics"


def test_unknown_course_is_404(client, auth):
    assert client.get("/courses/nope", headers=auth()).status_code == 404


def test_courses_by_category(client, auth):
    r = client.get("/courses?category=Security", headers=auth())
    assert [c["course_id"] for c in r.json()] == ["c-sec-101"]


def test_empty_category_is_empty_list_not_error(client, auth):
    r = client.get("/courses?category=Cooking", headers=auth())
    assert r.status_code == 200
    assert r.json() == []


@pytest.mark.parametrize("path", PROTECTED)
def test_no_identity_is_401(client, path):
    assert client.get(path).status_code == 401


@pytest.mark.parametrize("path", PROTECTED)
@pytest.mark.parametrize("bad", [
    {"signer": "arn:aws:elasticloadbalancing:ca-central-1:999999999999:loadbalancer/app/evil/x"},
    {"client": "another-client"},
    {"exp": 1},
    {"exp": "soon"},
    {"kid": "../../etc/passwd"},
    {"kid": "22222222-2222-2222-2222-222222222222"},
])
def test_bad_token_is_401(client, auth, path, bad):
    assert client.get(path, headers=auth(**bad)).status_code == 401


@pytest.mark.parametrize("path", PROTECTED)
def test_token_signed_by_another_key_is_401(client, auth, path):
    other = ec.generate_private_key(ec.SECP256R1())
    assert client.get(path, headers=auth(key=other)).status_code == 401


def test_token_without_sub_is_401(client, auth):
    assert client.get("/me", headers=auth(claims={"email": "nosub@example.com"})).status_code == 401


def test_tampered_payload_is_401(client, make_token):
    import base64
    import json
    header, _, signature = make_token().split(".")
    forged = base64.urlsafe_b64encode(json.dumps({"sub": "admin"}).encode()).decode().rstrip("=")
    r = client.get("/me", headers={"x-curio-identity": f"{header}.{forged}.{signature}"})
    assert r.status_code == 401


def test_identity_in_alb_header_name_is_not_used(client, make_token):
    # The API reads x-curio-identity only. The x-amzn-oidc-data name doesn't reach it
    # through the internal ALB, so it must not be relied on.
    assert client.get("/me", headers={"x-amzn-oidc-data": make_token()}).status_code == 401


def test_public_key_is_fetched_once_then_cached(client, auth, monkeypatch):
    import app.identity as identity
    calls = []
    original = identity.keys_http.get
    monkeypatch.setattr(identity.keys_http, "get", lambda url: calls.append(url) or original(url))
    _with_session([])
    client.get("/me", headers=auth())
    client.get("/me", headers=auth())
    assert len(calls) == 1
    assert calls[0].endswith("/11111111-1111-1111-1111-111111111111")
    assert "//" not in calls[0].split("://", 1)[1]


# ---------- GET /me/enrollments (Aurora, replaced by a fake session) ----------

class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self._rows


class FakeSession:
    """Stands in for the SQLAlchemy session. Records the parameters it was given."""

    def __init__(self, rows):
        self.rows = rows
        self.params = None

    def execute(self, sql, params):
        self.params = params
        return FakeResult(self.rows)


def _with_session(rows):
    session = FakeSession(rows)
    main.app.dependency_overrides[get_session] = lambda: session
    return session


def teardown_function():
    main.app.dependency_overrides.clear()


def test_enrollments_need_an_identity(client):
    _with_session([])
    assert client.get("/me/enrollments").status_code == 401


def test_enrollments_query_uses_the_callers_sub(client, auth):
    session = _with_session([])
    r = client.get("/me/enrollments", headers=auth())
    assert r.status_code == 200
    assert r.json() == []
    assert session.params == {"user_id": "user-1"}


def test_enrollments_get_title_and_category_from_the_catalog(client, auth):
    _with_session([
        {"enrollment_id": 1, "course_id": "c-net-101", "status": "assigned", "due_date": None,
         "assigned_at": None, "completed_at": None, "overdue": False},
        {"enrollment_id": 2, "course_id": "c-unknown", "status": "assigned", "due_date": None,
         "assigned_at": None, "completed_at": None, "overdue": False},
    ])
    body = client.get("/me/enrollments", headers=auth()).json()
    assert body[0]["title"] == "VPC Basics" and body[0]["category"] == "Networking"
    # A course missing from the catalog still comes back, without a title.
    assert body[1]["course_id"] == "c-unknown" and body[1]["title"] is None
