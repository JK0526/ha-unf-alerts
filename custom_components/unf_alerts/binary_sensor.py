"""Login state."""
from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .entity import UnfEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([LoginSensor(entry.runtime_data)])


class LoginSensor(UnfEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, scheduler) -> None:
        super().__init__(scheduler, "binary_sensor", "login")

    @property
    def is_on(self) -> bool:
        return self.scheduler.logged_in
