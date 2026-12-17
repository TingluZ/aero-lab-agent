from tests.conftest import register_and_login


def test_register_login_and_me(client):
    headers = register_and_login(client, "grace", "long-enough-pw")
    me = client.get("/api/user/me", headers=headers).json()["data"]
    assert me["username"] == "grace" and me["role"] == "user"


def test_short_password_rejected(client):
    res = client.post("/api/auth/register", json={"username": "bob", "password": "123"})
    assert res.status_code == 422


def test_wrong_password(client):
    register_and_login(client, "grace", "long-enough-pw")
    res = client.post("/api/auth/login", json={"username": "grace", "password": "nope-nope"})
    assert res.json()["code"] == 500 and "incorrect" in res.json()["message"]


def test_user_cannot_promote_self(client):
    headers = register_and_login(client)
    client.put("/api/user/me", json={"name": "Ada", "role": "admin"}, headers=headers)
    me = client.get("/api/user/me", headers=headers).json()["data"]
    assert me["name"] == "Ada" and me["role"] == "user"


def test_no_token(client):
    assert client.get("/api/studies").status_code == 401
