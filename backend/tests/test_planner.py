"""Привычки (серии, %, распорядок по времени) и задачи (срок, выполнение, удаление)."""

from __future__ import annotations

from datetime import date, timedelta

from app.api.planner import habit_stats
from app.models import Habit


def test_habit_streaks():
    today = date(2026, 11, 14)  # суббота
    h = Habit(
        name="Зарядка", target=1, weekdays=[0, 1, 2, 3, 4], start_date=today - timedelta(days=20)
    )
    d = lambda n: today - timedelta(days=n)  # noqa: E731
    # будни 3–13 ноября выполнены, кроме среды 4.11; выходные не запланированы
    logs = {d(n): 1 for n in range(1, 12) if d(n).weekday() < 5 and d(n) != date(2026, 11, 4)}
    st = habit_stats(h, logs, today)
    assert st["streak"] == 7  # 5–7.11 и 10–13.11: выходные серию не рвут
    assert st["best"] == 7
    h.target = 2
    assert habit_stats(h, logs, today)["streak"] == 0  # нужно 2 раза в день


def test_habits_and_tasks_api(client):
    today = date.today().isoformat()
    w = client.post("/api/habits", json={"name": "Вода", "emoji": "💧", "target": 3}).json()
    m = client.post("/api/habits", json={"name": "Подъём", "time": "06:30"}).json()
    assert client.post("/api/habits", json={"name": "x", "time": "25:00"}).status_code == 422
    assert [h["name"] for h in client.get("/api/habits").json()] == [
        "Подъём",
        "Вода",
    ]  # распорядок по времени - первым
    r = client.put(f"/api/habits/{w['id']}/log", json={"day": today, "value": 2}).json()
    assert r["logs"][today] == 2 and r["streak"] == 0
    r = client.put(f"/api/habits/{w['id']}/log", json={"day": today, "value": 3}).json()
    assert r["streak"] == 1 and r["rate30"] == 1
    assert (
        client.put(f"/api/habits/{w['id']}/log", json={"day": "2099-01-01", "value": 1}).status_code
        == 422
    )
    assert (
        today
        not in client.put(f"/api/habits/{w['id']}/log", json={"day": today, "value": 0}).json()[
            "logs"
        ]
    )
    assert client.delete(f"/api/habits/{m['id']}").status_code == 204

    t = client.post(
        "/api/tasks",
        json={
            "title": "Разобрать сделки недели",
            "due": today,
            "priority": 2,
            "list_name": "Трейдинг",
        },
    ).json()
    client.post("/api/tasks", json={"title": "Без срока"})
    t = client.put(f"/api/tasks/{t['id']}", json={**t, "done": True}).json()
    assert t["done"] and t["done_at"]
    data = client.get("/api/tasks").json()
    assert [x["title"] for x in data["items"]] == ["Без срока", "Разобрать сделки недели"] and data[
        "lists"
    ] == ["Трейдинг"]
    assert client.delete(f"/api/tasks/{t['id']}").status_code == 204
    assert len(client.get("/api/tasks").json()["items"]) == 1
