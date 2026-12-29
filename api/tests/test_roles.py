"""Tests for roles: user_roles (Aurora lookup) and require_roles (the 403 check).

Uses a small app that exists only in these tests, so the real API doesn't need
a manager-only route before step 20 adds one. The database is a fake session;
tokens are signed with the test key from conftest.py. Nothing calls AWS.
"""
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import identity
from app.db.session import get_session


class FakeSession:
    """Answers the users.role query. Records the parameters it was given."""

    def __init__(self, role=None, error=False):
        self.role, self.error, self.params = role, error, None

    def execute(self, sql, params):
        self.params = params
        if self.error:
            raise OperationalError("SELECT", params, Exception("db down"))
        rows = [] if self.role is None else [{"role": self.role}]
        return type("Result", (), {"mappings": lambda _self: rows})()


@pytest.fixture
def roles_app():
    app = FastAPI()

    @app.get("/managers-only")
    def managers_only(user: dict = Depends(identity.require_roles("manager", "admin"))):
        return {"sub": user["sub"], "roles": user["roles"]}

    return app


def client_with(app, session):
    app.dependency_overrides[get_session] = lambda: session
    return TestClient(app)


@pytest.mark.parametrize("role", ["manager", "admin"])
def test_allowed_role_gets_through(roles_app, auth, role):
    r = client_with(roles_app, FakeSession(role)).get("/managers-only", headers=auth())
    assert r.status_code == 200
    assert r.json() == {"sub": "user-1", "roles": [role]}


@pytest.mark.parametrize("role", ["learner", "instructor", None, "superuser"])
def test_without_an_allowed_role_is_403(roles_app, auth, role):
    # None: no users row. "superuser": a value that isn't a known role.
    r = client_with(roles_app, FakeSession(role)).get("/managers-only", headers=auth())
    assert r.status_code == 403
    assert r.json() == {"detail": "Not allowed"}


def test_lookup_uses_the_verified_sub(roles_app, auth):
    session = FakeSession("admin")
    client_with(roles_app, session).get("/managers-only", headers=auth(claims={"sub": "user-42"}))
    assert session.params == {"user_id": "user-42"}


def test_groups_in_the_token_are_ignored(roles_app, auth):
    # Even if a token did carry groups, only Aurora counts.
    token_claims = {"sub": "user-1", "cognito:groups": ["admin"]}
    r = client_with(roles_app, FakeSession("learner")).get("/managers-only", headers=auth(claims=token_claims))
    assert r.status_code == 403


def test_role_from_request_is_ignored(roles_app, auth):
    r = client_with(roles_app, FakeSession("learner")).get(
        "/managers-only?role=admin", headers={**auth(), "x-curio-role": "admin"}
    )
    assert r.status_code == 403


def test_database_error_is_503_not_403(roles_app, auth):
    r = client_with(roles_app, FakeSession(error=True)).get("/managers-only", headers=auth())
    assert r.status_code == 503


def test_no_identity_is_still_401(roles_app):
    assert client_with(roles_app, FakeSession("admin")).get("/managers-only").status_code == 401


def test_forged_token_is_401(roles_app, make_token):
    from cryptography.hazmat.primitives.asymmetric import ec

    token = make_token(key=ec.generate_private_key(ec.SECP256R1()))
    r = client_with(roles_app, FakeSession("admin")).get(
        "/managers-only", headers={identity.IDENTITY_HEADER: token}
    )
    assert r.status_code == 401


@pytest.mark.parametrize("allowed", [(), ("managers",), ("admin", "root")])
def test_unknown_or_missing_roles_fail_at_definition(allowed):
    with pytest.raises(ValueError):
        identity.require_roles(*allowed)
