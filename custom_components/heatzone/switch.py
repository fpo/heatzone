# /config/custom_components/heatzone/switch.py

from __future__ import annotations
import logging
from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from .entity import ZoneEntityCore
from .const import *

_LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# ANCHOR - Setup
# ---------------------------------------------------------------------------

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, 
                            async_add_entities: AddEntitiesCallback) -> None:
    """Set up switch entities for all zones."""
    zones = entry.options.get("zones", {})
    entities: list[SwitchEntity] = []

    for zone_id, zone_data in zones.items():
        zone_name = zone_data.get("name")
        entities.append(ZonePresentSwitch(hass, entry, zone_id, zone_name))
        entities.append(ZoneBoostSwitch(hass, entry, zone_id, zone_name))

    _LOGGER.debug("Setting up %d switch entities for %d zones", 
                  len(entities), len(zones))
    
    async_add_entities(entities)

# -----------------------------------------------------------------------------
# ANCHOR - Base class switches
# -----------------------------------------------------------------------------

class ZoneSwitchBase(ZoneEntityCore, SwitchEntity):
    """Base class for all zone-based switch entities."""

    _attr_icon: str | None = None
    _attr_is_on: bool = False

    @property
    def is_on(self) -> bool:
        """Return true if the switch is on."""
        return self._attr_is_on

    async def async_added_to_hass(self) -> None:
        """Restore last known state (boolean switches)."""
        await super().async_added_to_hass()  # führt ZoneEntityCore-Restore aus
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in ("on", "off"):
            self._attr_is_on = last_state.state == "on"
            _LOGGER.debug(f"Restored {self.entity_id} to {self._attr_is_on}")

# -----------------------------------------------------------------------------
# ANCHOR - Zone present switch
# -----------------------------------------------------------------------------

class ZonePresentSwitch(ZoneSwitchBase):
    """Switches a zone to present/absent."""
    _attr_icon = "mdi:radiator"
    _attr_unique_suffix = "present"
    _attr_name_suffix = "Present"
    _attr_is_on = True  # new zones are "present"
    _update_temps = True

    async def async_turn_on(self, **kwargs) -> None:
        _LOGGER.info("[%s] Present", self._zone_id)
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        _LOGGER.info("[%s] Absent", self._zone_id)
        self._attr_is_on = False
        self.async_write_ha_state()

# -----------------------------------------------------------------------------
# ANCHOR - Zone-Boost-Switch
# -----------------------------------------------------------------------------

class ZoneBoostSwitch(ZoneSwitchBase):
    """A time-limited boost switch."""
    _attr_icon = "mdi:fire"
    _attr_unique_suffix = "boost"
    _attr_name_suffix = "Boost"
    _update_temps = True

    def __init__(self, hass, entry, zone_id, zone_name):
        super().__init__(hass, entry, zone_id, zone_name)

    async def async_added_to_hass(self) -> None:
        """The manager decides whether a boost is running, not the history."""
        await super().async_added_to_hass()
        self._attr_is_on = self._manager.is_boost_active(self._zone_id)

        @callback
        def _boost_stopped():
            self._attr_is_on = False
            self.async_write_ha_state()

        self.async_on_remove(async_dispatcher_connect(
            self.hass, f"zone_boost_stopped_{self._zone_id}", _boost_stopped))

    async def async_turn_on(self, **kwargs) -> None:  
        """Start Boost."""
        self._attr_is_on = True
        self._manager.start_boost(self._zone_id)
        self.async_write_ha_state()
        
    async def async_turn_off(self, **kwargs) -> None:  
        """Cancel Boost manual."""
        self._attr_is_on = False
        if self._manager.is_boost_active(self._zone_id):
            self._manager.stop_boost(self._zone_id)
        self.async_write_ha_state()