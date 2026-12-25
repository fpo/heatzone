from __future__ import annotations
from homeassistant.components.select import SelectEntity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from .entity import ZoneEntityCore
from .const import *

import logging
_LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# ANCHOR - Setup
# ---------------------------------------------------------------------------

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, 
                            async_add_entities: AddEntitiesCallback) -> None:
    """Set up select entities for all zones."""
    zones = entry.options.get("zones") or entry.data.get("zones", {})
    entities: list[SelectEntity] = []

    for zone_id, zone_data in zones.items():
        zone_name = zone_data.get("name")
        entities.append(ZoneModeSelect(hass, entry, zone_id, zone_name))

    _LOGGER.debug("Setting up %d select entities", len(entities))
    async_add_entities(entities)

# ---------------------------------------------------------------------------
# ANCHOR - Zone mode select
# ---------------------------------------------------------------------------

class ZoneModeSelect(ZoneEntityCore, SelectEntity):
    """Zone mode."""

    _attr_icon = "mdi:radiator"
    _attr_name_suffix = "Modus"
    _attr_unique_suffix = "mode"
    _attr_options = HEATER_MODES
    _update_temps = True

    async def async_added_to_hass(self) -> None:
        """Restore the last mode, default is off."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in self.options:
            self._attr_current_option = last_state.state
        else:
            self._attr_current_option = HeaterMode.OFF.value
        self.async_write_ha_state()

    async def async_select_option(self, option: str) -> None:
        """Set the mode."""
        self._attr_current_option = option
        self.async_write_ha_state()