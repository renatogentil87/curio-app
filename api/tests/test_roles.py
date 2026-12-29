"""Tests for require_roles (the 403 role check).

Uses a small app that exists only in these tests, so the real API doesn't need
a manager-only route before step 20 adds one. Tokens are signed with the test
key from conftest.py; nothing calls AWS.
"""
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import identity


@pytest.fixture
def roles_client():
    app = FastAPI()

    @app.get("/managers-only")
    def managers_only(user: dict = Depends(identity.require_roles("manager", "admin"))):
        return {"sub": user["sub"]}

    return TestClient(app)


def groups(*names):
    return {"sub": "user-1", "cognito:groups": list(names)}


@pytest.mark.parametrize("role", ["manager", "admin"])
def test_allowed_role_gets_through(roles_client, auth, role):
    r = roles_client.get("/managers-only", headers=auth(claims=groups(role)))
    assert r.status_code == 200
    assert r.json() == {"sub": "user-1"}


def test_one_allowed_role_among_several_is_enough(roles_client, auth):
    r = roles_client.get("/managers-only", headers=auth(claims=groups("learner", "manager")))
    assert r.status_code == 200


@pytest.mark.parametrize("claims", [groups("learner"), groups("instructor"), groups(), {"sub": "user-1"}])
def test_without_an_allowed_role_is_403(roles_client, auth, claims):
    r = roles_client.get("/managers-only", headers=auth(claims=claims))
    assert r.status_code == 403
    assert r.json() == {"detail": "Not allowed"}


def test_single_group_as_string_is_handled(roles_client, auth):
    # Some tokens carry one group as a plain string instead of a list.
    r = roles_client.get("/managers-only", headers=auth(claims={"sub": "user-1", "cognito:groups": "manager"}))
    assert r.status_code == 200


def test_no_identity_is_still_401_not_403(roles_client):
    assert roles_client.get("/managers-only").status_code == 401


def test_forged_token_is_401(roles_client, make_token):
    from cryptography.hazmat.primitives.asymmetric import ec

    other_key = ec.generate_private_key(ec.SECP256R1())
    token = make_token(claims=groups("admin"), key=other_key)
    r = roles_client.get("/managers-only", headers={identity.IDENTITY_HEADER: token})
    assert r.status_code == 401


def test_role_from_request_is_ignored(roles_client, auth):
    # A role in a header or query string must never count; only the token does.
    r = roles_client.get(
        "/managers-only?role=admin",
        headers={**auth(claims=groups("learner")), "x-curio-role": "admin"},
    )
    assert r.status_code == 403


@pytest.mark.parametrize("allowed", [(), ("managers",), ("admin", "root")])
def test_unknown_or_missing_roles_fail_at_definition(allowed):
    with pytest.raises(ValueError):
        identity.require_roles(*allowed)
