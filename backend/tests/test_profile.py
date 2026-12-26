"""Профиль: сохранение, вещи и первые шаги."""

from __future__ import annotations

from datetime import date


def _profile(client, **data):
    r = client.put("/api/profile", json=data)
    assert r.status_code == 200, r.text
    return r.json()


def _item(profile, key):
    return next(i for i in profile["items"] if i["id"] == key)


def test_new_journal_has_no_profile(client):
    p = client.get("/api/profile").json()
    assert not p["created"] and p["name"] == ""
    assert not any(s["done"] for s in p["steps"])
    assert not any(i["open"] for i in p["items"])


def test_partial_update_keeps_the_rest(client):
    _profile(client, name="Саша", hero="owl", color="blue")
    p = _profile(client, tour_done=True)
    assert p["created"] and p["tour_done"]
    assert (p["name"], p["hero"], p["color"]) == ("Саша", "owl", "blue")
    assert client.put("/api/profile", json={"hero": "cat"}).status_code == 422
    assert client.put("/api/profile", json={"name": "x" * 41}).status_code == 422
    assert client.get("/api/profile").json()["hero"] == "owl"


def test_sections_limit_steps_and_items(client):
    p = _profile(client, sections="money")
    assert [s["id"] for s in p["steps"]] == ["wallet", "operation", "wish"]
    assert {i["id"] for i in p["items"]} == {"cap", "backpack", "scarf"}
    p = _profile(client, sections="trade")
    assert [s["id"] for s in p["steps"]] == ["account", "trade"]


def test_items_follow_records(client):
    """Вещь открывается по записям и пропадает, если их удалили."""
    today = str(date.today())
    wallet = client.post("/api/fin/wallets", json={"name": "Карта", "opened_at": today}).json()
    ops = [
        client.post(
            "/api/fin/operations",
            json={
                "kind": "expense",
                "wallet_id": wallet["id"],
                "amount": 10,
                "at": f"{today}T10:00",
            },
        ).json()
        for _ in range(19)
    ]
    p = _profile(client, item="cap")
    assert p["item"] is None and _item(p, "cap")["done"] == 19
    assert {s["id"]: s["done"] for s in p["steps"]}["operation"]
    data = {"kind": "income", "wallet_id": wallet["id"], "amount": 5}
    client.post("/api/fin/operations", json={**data, "at": f"{today}T11:00"})
    p = client.get("/api/profile").json()
    assert _item(p, "cap")["open"] and p["item"] == "cap"
    client.delete(f"/api/fin/operations/{ops[0]['id']}")
    p = client.get("/api/profile").json()
    assert not _item(p, "cap")["open"] and p["item"] is None
