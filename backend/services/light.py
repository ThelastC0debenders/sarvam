"""Tell day from night, so riders are never sent to look for something they cannot see."""

from datetime import datetime, time, timedelta, timezone
from typing import Literal

from config import settings

Light = Literal["day", "night"]

# India has one time zone and no daylight saving, so a fixed offset is enough.
IST = timezone(timedelta(hours=5, minutes=30))
NIGHT_STARTS = time(18, 30)
DAY_STARTS = time(6, 0)


def period_at(moment: datetime) -> Light:
    clock = moment.astimezone(IST).time()
    return "night" if clock >= NIGHT_STARTS or clock < DAY_STARTS else "day"


def period() -> Light:
    if settings.light_mode != "auto":
        return settings.light_mode
    return period_at(datetime.now(IST))
