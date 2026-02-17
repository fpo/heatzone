# /config/custom_components/heatzone/binary_sensor.py

from __future__ import annotations
from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import STATE_ON, EVENT_STATE_CHANGED
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback, Event
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from .entity import ZoneEntityCore
from .const import *
import logging

_LOGGER = logging.getLogger(__name__)

# -----------------------------------------------------------------------------
# ANCHOR - Setup
# -----------------------------------------------------------------------------

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback,) -> None:
    """Set up sensor entities for all zones."""
    
    zones = entry.options.get("zones", {})
    entities: list[BinarySensorEntity] = []
    
    entities.append(GlobalHeatingBinarySensor(hass, entry))

    for zone_id, zone_data in zones.items():
        zone_name = zone_data.get("name")
        entities.append(ZoneWindowContactBinarySensor(hass, entry, zone_id, zone_name))

    _LOGGER.debug("Setting up %d binary_sensor entities for %d zones", len(entities), len(zones))
    async_add_entities(entities)

# -----------------------------------------------------------------------------
# ANCHOR - global heating binary sensor
# -----------------------------------------------------------------------------

class GlobalHeatingBinarySensor(ZoneEntityCore, BinarySensorEntity):
    """Global heating binary sensor."""
    
    _attr_unique_suffix = "heating"
    _attr_name_suffix = "Heating"
    _attr_device_class = "heat"
    _attr_is_global = True
    _update_temps = False
    
    def __init__(self, hass, entry):
        super().__init__(hass, entry)
        self._unsub_dispatcher = None
    
    async def async_added_to_hass(self):
        """Subscribe to dispatcher signals."""
        await super().async_added_to_hass()
        
        # Initial state from manager
        if self._manager:
            self._attr_is_on = self._manager.global_heating_demand
            self.async_write_ha_state()  # Startwert sofort schreiben
        
        @callback
        def _handle_heating_switch(data: dict):
            self._attr_is_on = data["demand"]
            self.async_write_ha_state()
        
        self._unsub_dispatcher = async_dispatcher_connect(
            self.hass,
            f"{DOMAIN}_heating_switch",
            _handle_heating_switch
        )
    
    async def async_will_remove_from_hass(self):
        """Unsubscribe from dispatcher."""
        if self._unsub_dispatcher:
            self._unsub_dispatcher()
        await super().async_will_remove_from_hass()

# -----------------------------------------------------------------------------
# ANCHOR - Status of all window contacts in a zone
# -----------------------------------------------------------------------------

class ZoneWindowContactBinarySensor(ZoneEntityCore, BinarySensorEntity):
    """Status of all window contacts in a zone."""
    
    _attr_unique_suffix = "window_status"
    _attr_device_class = BinarySensorDeviceClass.WINDOW
    _attr_icon = "mdi:window-open-variant"
    _attr_name_suffix = "Window status"
    
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, 
                 zone_id: str, zone_name: str):
        """Initialize the zone window sensor."""
        super().__init__(hass, entry, zone_id, zone_name)
        
        self._window_entities = self._zone_data.get("window_entities", [])
        self._attr_is_on = False
        self._unsub = None
        
    async def async_added_to_hass(self):
        """Run when entity is added to hass."""
        await super().async_added_to_hass()
        
        # Initial state update
        self._update_state()
        
        # Track state changes of all window entities
        if self._window_entities:
            @callback
            def _handle_window_state_change(event: Event):
                """Handle state changes of window entities."""
                if event.data.get("entity_id") in self._window_entities:
                    self._update_state()
                    self.async_write_ha_state()
            
            self._unsub = self.hass.bus.async_listen(
                EVENT_STATE_CHANGED,
                _handle_window_state_change
            )
    
    async def async_will_remove_from_hass(self):
        """Run when entity will be removed from hass."""
        if self._unsub:
            self._unsub()
            self._unsub = None
    
    def _update_state(self):
        """Update the sensor state by checking all window entities."""
        # Check if any window is open
        is_open = False
        
        for entity_id in self._window_entities:
            state = self.hass.states.get(entity_id)
            if state is None:
                continue
            
            # Check for "on" or "open" state
            if state.state in ["on", "open"]:
                is_open = True
                break
        
        self._attr_is_on = is_open
        
        # set manager window logic for delay handling
        if is_open:
            self._manager.on_window_opened(self._zone_id)
        else:
            self._manager.on_window_closed(self._zone_id)        
        
        _LOGGER.debug("[%s] Window status updated: %s", self._zone_id, "open" if is_open else "closed")
    
    @property
    def is_on(self):
        """Return true if any window is open."""
        return self._attr_is_on
    