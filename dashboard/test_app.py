import json
import os

import pytest

os.environ["LOCAL_DEV"] = "1"
os.environ["FIREBASE_PROJECT_ID"] = "test-project"


@pytest.fixture()
def dash(tmp_path, monkeypatch):
    import app as d

    (tmp_path / "part-00000").write_text(json.dumps({"meta": {"rows_clean": 1}, "totals": {}}))
    monkeypatch.setattr(d, "RESULTS_URI", str(tmp_path))
    monkeypatch.setattr(d, "ALLOWED_EMAILS", {"ok@example.com"})
    d._cache["data"] = None
    return d


def fake_verify(claims):
    def _verify(token):
        if token != "good":
            raise ValueError("bad token")
        return claims
    return _verify


def test_health_is_public(dash):
    assert dash.app.test_client().get("/health").status_code == 200


def test_api_requires_login(dash):
    assert dash.app.test_client().get("/api/results").status_code == 401


def test_home_redirects_to_login(dash):
    r = dash.app.test_client().get("/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_login_page_loads(dash):
    assert dash.app.test_client().get("/login").status_code == 200


def test_no_token(dash):
    r = dash.app.test_client().post("/auth/session", json={})
    assert r.status_code == 400


def test_bad_token(dash, monkeypatch):
    monkeypatch.setattr(dash, "verify_token", fake_verify({}))
    r = dash.app.test_client().post("/auth/session", json={"idToken": "forged"})
    assert r.status_code == 401


def test_unverified_email_rejected(dash, monkeypatch):
    monkeypatch.setattr(dash, "verify_token", fake_verify({"email": "ok@example.com", "email_verified": False}))
    r = dash.app.test_client().post("/auth/session", json={"idToken": "good"})
    assert r.status_code == 403


def test_email_not_on_allowlist_rejected(dash, monkeypatch):
    monkeypatch.setattr(dash, "verify_token", fake_verify({"email": "evil@example.com", "email_verified": True}))
    c = dash.app.test_client()
    assert c.post("/auth/session", json={"idToken": "good"}).status_code == 403
    assert c.get("/api/results").status_code == 401


def test_allowed_user_gets_results(dash, monkeypatch):
    monkeypatch.setattr(dash, "verify_token", fake_verify({"email": "OK@example.com", "email_verified": True}))
    c = dash.app.test_client()
    assert c.post("/auth/session", json={"idToken": "good"}).status_code == 200
    r = c.get("/api/results")
    assert r.status_code == 200 and r.get_json()["meta"]["rows_clean"] == 1


def test_empty_allowlist_blocks_everyone(dash, monkeypatch):
    monkeypatch.setattr(dash, "ALLOWED_EMAILS", set())
    monkeypatch.setattr(dash, "verify_token", fake_verify({"email": "ok@example.com", "email_verified": True}))
    assert dash.app.test_client().post("/auth/session", json={"idToken": "good"}).status_code == 403


def test_logout_clears_session(dash, monkeypatch):
    monkeypatch.setattr(dash, "verify_token", fake_verify({"email": "ok@example.com", "email_verified": True}))
    c = dash.app.test_client()
    c.post("/auth/session", json={"idToken": "good"})
    c.get("/logout")
    assert c.get("/api/results").status_code == 401
