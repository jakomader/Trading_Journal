"""Привычки, распорядок дня и задачи."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Habit, HabitLog, Task
from ..schemas import HabitIn, HabitLogIn, TaskIn
from .deps import SessionDep, not_found

router = APIRouter(prefix="/api", tags=["Привычки и задачи"])


def _checkpoint(session: Session) -> None:
    """Удалённое не остаётся в журнале записи SQLite."""
    with session.get_bind().connect() as c:
        c.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")


# Привычки


def _scheduled(habit: Habit, day: date) -> bool:
    return day >= habit.start_date and day.weekday() in (habit.weekdays or [])


def habit_stats(habit: Habit, logs: dict[date, int], today: date) -> dict:
    """Серия - подряд выполненные запланированные дни (невыполненное сегодня серию не рвёт), лучшая серия, % за 30 дней."""
    done = lambda d: logs.get(d, 0) >= habit.target  # noqa: E731
    streak, d = 0, today
    if _scheduled(habit, d) and not done(d):
        d -= timedelta(days=1)
    while d >= habit.start_date:
        if _scheduled(habit, d):
            if not done(d):
                break
            streak += 1
        d -= timedelta(days=1)
    best = cur = 0
    d = habit.start_date
    while d <= today:
        if _scheduled(habit, d):
            cur = cur + 1 if done(d) else (0 if d < today else cur)
            best = max(best, cur)
        d += timedelta(days=1)
    days30 = [today - timedelta(days=i) for i in range(30)]
    planned = [x for x in days30 if _scheduled(habit, x) and (x < today or done(x))]
    return {
        "streak": streak,
        "best": best,
        "rate30": sum(1 for x in planned if done(x)) / len(planned) if planned else None,
        "total": sum(1 for x, v in logs.items() if v >= habit.target),
    }


def _habit_out(habit: Habit, logs: dict[date, int], start: date, today: date) -> dict:
    return {
        "id": habit.id,
        "name": habit.name,
        "emoji": habit.emoji,
        "color": habit.color,
        "time": habit.time,
        "weekdays": habit.weekdays,
        "target": habit.target,
        "start_date": habit.start_date,
        "position": habit.position,
        "archived": habit.archived,
        "logs": {d.isoformat(): v for d, v in logs.items() if d >= start},
        **habit_stats(habit, logs, today),
    }


def _logs(session: Session, ids: list[int]) -> dict[int, dict[date, int]]:
    out: dict[int, dict[date, int]] = {i: {} for i in ids}
    for log in session.scalars(select(HabitLog).where(HabitLog.habit_id.in_(ids))):
        out[log.habit_id][log.day] = log.value
    return out


@router.get("/habits")
def habits(days: int = 182, archived: bool = False, session: Session = SessionDep):
    today = date.today()
    query = select(Habit).order_by(Habit.time.is_(None), Habit.time, Habit.position, Habit.id)
    if not archived:
        query = query.where(Habit.archived.is_(False))
    hs = list(session.scalars(query))
    logs = _logs(session, [h.id for h in hs])
    start = today - timedelta(days=max(1, min(days, 800)) - 1)
    return [_habit_out(h, logs[h.id], start, today) for h in hs]


def _habit_apply(habit: Habit, data: HabitIn) -> None:
    for k, v in data.model_dump(exclude={"start_date"}).items():
        if isinstance(v, str):
            v = v.strip() or (None if k != "name" else v)
        setattr(habit, k, v)
    if data.start_date:
        habit.start_date = data.start_date


def _get_habit(session: Session, hid: int) -> Habit:
    habit = session.get(Habit, hid)
    if habit is None:
        raise not_found("Привычка")
    return habit


def _one(session: Session, habit: Habit) -> dict:
    today = date.today()
    return _habit_out(
        habit, _logs(session, [habit.id])[habit.id], today - timedelta(days=181), today
    )


@router.post("/habits", status_code=201)
def create_habit(data: HabitIn, session: Session = SessionDep):
    habit = Habit(start_date=data.start_date or date.today())
    _habit_apply(habit, data)
    habit.position = data.position or (session.scalar(select(func.max(Habit.position))) or 0) + 1
    session.add(habit)
    session.commit()
    return _one(session, habit)


@router.put("/habits/{hid}")
def update_habit(hid: int, data: HabitIn, session: Session = SessionDep):
    h = _get_habit(session, hid)
    _habit_apply(h, data)
    session.commit()
    return _one(session, h)


@router.delete("/habits/{hid}", status_code=204)
def delete_habit(hid: int, session: Session = SessionDep):
    h = _get_habit(session, hid)
    for log in session.scalars(select(HabitLog).where(HabitLog.habit_id == h.id)):
        session.delete(log)
    session.flush()
    session.delete(h)
    session.commit()
    _checkpoint(session)
    return Response(status_code=204)


@router.put("/habits/{hid}/log")
def log_habit(hid: int, data: HabitLogIn, session: Session = SessionDep):
    """Сколько раз выполнено за день; 0 - отметка снимается."""
    h = _get_habit(session, hid)
    if data.day > date.today():
        raise HTTPException(422, "Нельзя отметить будущий день")
    log = session.scalar(
        select(HabitLog).where(HabitLog.habit_id == h.id, HabitLog.day == data.day)
    )
    if data.value == 0:
        if log:
            session.delete(log)
    elif log:
        log.value = data.value
    else:
        session.add(HabitLog(habit_id=h.id, day=data.day, value=data.value))
    session.commit()
    return _one(session, h)


# Задачи


def _task_out(task: Task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "notes": task.notes,
        "due": task.due,
        "priority": task.priority,
        "list_name": task.list_name,
        "position": task.position,
        "done": task.done_at is not None,
        "done_at": task.done_at,
        "created_at": task.created_at,
    }


@router.get("/tasks")
def tasks(done_days: int = 30, session: Session = SessionDep):
    """Все открытые задачи и выполненные за последние done_days дней."""
    since = datetime.now() - timedelta(days=done_days)
    rows = session.scalars(
        select(Task)
        .where((Task.done_at.is_(None)) | (Task.done_at >= since))
        .order_by(
            Task.done_at.is_not(None),
            Task.due.is_(None),
            Task.due,
            Task.priority.desc(),
            Task.position,
            Task.id,
        )
    )
    lists = sorted(x for x in session.scalars(select(Task.list_name).distinct()) if x)
    return {"items": [_task_out(t) for t in rows], "lists": lists}


def _task_apply(task: Task, data: TaskIn) -> None:
    task.title = data.title.strip()
    task.notes = (data.notes or "").strip() or None
    task.due, task.priority, task.position = data.due, data.priority, data.position
    task.list_name = (data.list_name or "").strip() or None
    if data.done and task.done_at is None:
        task.done_at = datetime.now()
    elif not data.done:
        task.done_at = None


@router.post("/tasks", status_code=201)
def create_task(data: TaskIn, session: Session = SessionDep):
    task = Task()
    _task_apply(task, data)
    task.position = data.position or (session.scalar(select(func.max(Task.position))) or 0) + 1
    session.add(task)
    session.commit()
    return _task_out(task)


def _get_task(session: Session, tid: int) -> Task:
    task = session.get(Task, tid)
    if task is None:
        raise not_found("Задача")
    return task


@router.put("/tasks/{tid}")
def update_task(tid: int, data: TaskIn, session: Session = SessionDep):
    task = _get_task(session, tid)
    _task_apply(task, data)
    session.commit()
    return _task_out(task)


@router.delete("/tasks/{tid}", status_code=204)
def delete_task(tid: int, session: Session = SessionDep):
    session.delete(_get_task(session, tid))
    session.commit()
    _checkpoint(session)
    return Response(status_code=204)
