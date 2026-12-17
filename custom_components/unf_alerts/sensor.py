"""Sensors: warning count, last success, login age."""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfTime

from .entity import UnfEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    s = entry.runtime_data
    async_add_entities([WarningsSensor(s), LastSuccessSensor(s), LoginAgeSensor(s)])


class WarningsSensor(UnfEntity, SensorEntity):
    _attr_native_unit_of_measurement = "人"

    def __init__(self, scheduler) -> None:
        super().__init__(scheduler, "sensor", "warnings")

    @property
    def native_value(self):
        last = self.scheduler.data["last_result"]
        return last["count"] if last else None

    @property
    def extra_state_attributes(self):
        last = self.scheduler.data["last_result"] or {}
        return {"people": last.get("people", []), "checked_at": last.get("checked_at"),
                "manual": last.get("manual")}


class LastSuccessSensor(UnfEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, scheduler) -> None:
        super().__init__(scheduler, "sensor", "last_success")

    @property
    def native_value(self):
        at = self.scheduler.data["last_success_at"]
        return datetime.fromisoformat(at) if at else None


class LoginAgeSensor(UnfEntity, SensorEntity):
    _attr_native_unit_of_measurement = UnitOfTime.DAYS
    _attr_suggested_display_precision = 1

    def __init__(self, scheduler) -> None:
        super().__init__(scheduler, "sensor", "login_age")

    @property
    def native_value(self):
        since = self.scheduler.data["login"]["since"]
        if not since:
            return None
        return round((self.scheduler.now() - datetime.fromisoformat(since)).total_seconds() / 86400, 1)

    @property
    def extra_state_attributes(self):
        login = self.scheduler.data["login"]
        return {"since": login["since"], "history": [h["days"] for h in login["history"][-5:]]}
