"""Yerevan dates for the leadership agenda. Pure planning, no delivery."""
from calendar import monthrange
from datetime import date, datetime, timedelta

from app.services.goals_2027_plan import END, START, YEREVAN


def agenda(day: date) -> list[str]:
    if not START <= day <= END:
        return []
    items = []
    if day.weekday() == 0:
        items.append("Отчёт и задачи недели")
    if day.weekday() == 4:
        items.append("Прогресс и незавершённые задачи")
    if day.day == 1:
        items.append("Цели нового месяца")
    if day.day == monthrange(day.year, day.month)[1]:
        items.append("Итоги и аналитика месяца")
    if day == date(2027, 4, 30):
        items.append("Оценка руководителей")
    if day == END:
        items.append("Итоги первого полугодия")
    return items


def upcoming(today: date) -> list[dict]:
    day = max(START, today)
    result = []
    while day <= END:
        for text in agenda(day):
            result.append({"date": day.isoformat(), "title": text})
        day += timedelta(days=1)
    return result


def task_reminders(deadline: datetime) -> dict[str, datetime]:
    local = deadline.astimezone(YEREVAN)
    return {
        "assignee": local - timedelta(hours=24),
        "due": local,
        "supervisor": local + timedelta(days=1),
    }
