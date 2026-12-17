"""Manual query button."""
from homeassistant.components.button import ButtonEntity

from .entity import UnfEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([QueryNowButton(entry.runtime_data)])


class QueryNowButton(UnfEntity, ButtonEntity):
    def __init__(self, scheduler) -> None:
        super().__init__(scheduler, "button", "query_now")

    async def async_press(self) -> None:
        await self.scheduler.async_query_now()
