# FIXME - create status - /config/custom_components/heatzone/sensor.py

from __future__ import annotations
from homeassistant.const import UnitOfTemperature
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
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

async def async_setup_entry(hass: HomeAssistant,entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback,) -> None:
    """Set up sensor entities for all zones."""
    zones = entry.options.get("zones", {})
    entities: list[SensorEntity] = []

    # global sensor
    entities.append(GlobalTempDiffSensor(hass, entry))

    for zone_id, zone_data in zones.items():
        zone_name = zone_data.get("name")
        entities.append(ZoneCurrentTemperatureSensor(hass, entry, zone_id, zone_name))
        entities.append(ZoneCurrentHumiditySensor(hass, entry, zone_id, zone_name))
        entities.append(ZoneTargetTemperatureSensor(hass, entry, zone_id, zone_name))

    _LOGGER.debug("Setting up %d sensor entities for %d zones",
                  len(entities), len(zones))
    async_add_entities(entities)

# -----------------------------------------------------------------------------
# ANCHOR - Base class for all sensors
# -----------------------------------------------------------------------------

class ZoneSensorBase(ZoneEntityCore, SensorEntity):
    """Base class for all sensors."""

    _attr_icon: str | None = None
    _attr_native_unit_of_measurement: str | None = None
    _attr_device_class: SensorDeviceClass | None = None

# -----------------------------------------------------------------------------
# Target Temperature Sensor
# -----------------------------------------------------------------------------

class ZoneTargetTemperatureSensor(ZoneSensorBase):
    """Zeigt den Sollwert der Zone abhängig vom Modus an."""

    _attr_icon = "mdi:thermostat-box"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_name_suffix = "Target temperature"
    _attr_unique_suffix = "target_temperature"
    _attr_should_poll = False  # don't poll
    _update_temps = False      # don't update temp comes from update_temps

    def __init__(self, hass, entry, zone_id: str, zone_name: str ):
        super().__init__(hass, entry, zone_id, zone_name)
        self._attr_native_value = None
    
    async def async_added_to_hass(self):
        await super().async_added_to_hass()

        self._unsub = async_dispatcher_connect(
            self.hass,
            f"zone_target_temp_update_{self._zone_id}",
            self._handle_set_temp
        )

    async def async_will_remove_from_hass(self):
        """cleanup if entity is removed."""
        try:
            if getattr(self, "_unsub", None):
                self._unsub()
                self._unsub = None
        except Exception: 
            _LOGGER.error(
                "Error removing the dispatcher listener for zone %s",
                self._zone_id)
            
    async def _handle_set_temp(self, temperature):
        await self.async_set_temperature(temperature)
    
    async def async_set_temperature(self, temperature: float):
        """used by manager to set the temperature"""
        _LOGGER.debug(f"Setting target temperature for zone "
                      f"{self._zone_id} to {temperature}")
        self._attr_native_value = temperature   # new value
        self.async_write_ha_state()             # update state

            
# -----------------------------------------------------------------------------
# ANCHOR - Mirror sensors
# -----------------------------------------------------------------------------


# -----------------------------------------------------------------------------
# ANCHOR - Base class for sensors monitoring a single entity from zone data
# -----------------------------------------------------------------------------

class ZoneMonitorEntitySensor(ZoneEntityCore, SensorEntity):
    """Base class for sensors monitoring a single entity from zone data."""
    _attr_monitor_entity = None 

    @property
    def _target_entity_id(self):
        """Get the configured entity ID to monitor."""
        return self._zone_data.get(self._attr_monitor_entity)

    async def async_added_to_hass(self):
        """Run when entity is added to hass."""
        await super().async_added_to_hass()
        
        target = self._target_entity_id
        if target:
            _LOGGER.debug("[%s] Monitoring %s: %s", self._zone_id, self._attr_monitor_entity, target)
            self.async_on_remove(
                async_track_state_change_event(
                    self.hass, [target], self._handle_target_state_change
                )
            )
        
        self._update_state()

    @callback
    def _handle_target_state_change(self, event: Event):
        """Handle state changes of the monitored entity."""
        self._update_state()
        self.async_write_ha_state()

    def _update_state(self):
        """Update the sensor state from the target entity."""
        target = self._target_entity_id
        
        if not target:
            self._attr_native_value = None
            return
        
        state = self.hass.states.get(target)
        if state is None or state.state in ("unknown", "unavailable"):
            self._attr_native_value = None
            return
        
        try:
            self._attr_native_value = float(state.state)
        except (ValueError, TypeError):
            self._attr_native_value = None
            _LOGGER.warning("[%s] Could not parse value for %s: %s", 
                            self._zone_id, self._attr_monitor_entity, state.state)

# -----------------------------------------------------------------------------
# ANCHOR - Current Temperature Status
# -----------------------------------------------------------------------------

class ZoneCurrentTemperatureSensor(ZoneMonitorEntitySensor):
    """Reflects the current temperature."""
    _attr_monitor_entity = "temperature_entity"
    _attr_unique_suffix = "temperature_sensor"
    _attr_select_suffix = "temperature_sensor"
    _attr_native_unit_of_measurement = "°C"
    _attr_icon = "mdi:thermometer"
    _attr_name_suffix = "Actual temperature"
    _update_temps = True

    async def async_added_to_hass(self):
        """Also follow the thermostats if there is no external sensor."""
        await super().async_added_to_hass()
        # recalculate if the calibration value changes
        self.async_on_remove(async_track_state_change_event(
            self.hass, [self._calibrate_entity_id],
            self._handle_target_state_change))
        climates = self._zone_data.get("climate_entities", [])
        if not self._target_entity_id and climates:
            self.async_on_remove(async_track_state_change_event(
                self.hass, climates, self._handle_target_state_change))

    @property
    def _calibrate_entity_id(self):
        return f"number.{self._zone_id}_temp_calibrate"

    def _update_state(self):
        """Measured temperature plus calibration offset."""
        self._read_temperature()
        state = self.hass.states.get(self._calibrate_entity_id)
        try:
            offset = float(state.state)
        except (AttributeError, TypeError, ValueError):
            return
        if self._attr_native_value is not None:
            self._attr_native_value = round(self._attr_native_value + offset, 1)

    def _read_temperature(self):
        """External sensor if configured, else the internal one(s)."""
        if self._target_entity_id:
            super()._update_state()
            return

        values = []
        for entity_id in self._zone_data.get("climate_entities", []):
            state = self.hass.states.get(entity_id)
            value = state.attributes.get("current_temperature") if state else None
            if value is not None:
                values.append(float(value))
        self._attr_native_value = (
            round(sum(values) / len(values), 1) if values else None)
 
# -----------------------------------------------------------------------------
# ANCHOR - Current Humidity Status
# -----------------------------------------------------------------------------

class ZoneCurrentHumiditySensor(ZoneMonitorEntitySensor):
    """Reflects the current humidity."""
    _attr_monitor_entity = "humidity_entity"
    _attr_unique_suffix = "humidity_sensor"
    _attr_select_suffix = "humidity_sensor"
    _attr_native_unit_of_measurement = "%"
    _attr_icon = "mdi:water-percent"
    _attr_name_suffix = "Humidity"
    

# -----------------------------------------------------------------------------
# Status sensor
# -----------------------------------------------------------------------------

# FIXME - Create one

class ZoneStatusSensor(ZoneSensorBase):
    """Displays the current heating status of the zone based on mode, 
       boost, and window condition."""

    _attr_icon = "mdi:home-thermometer-outline"
    _attr_name_suffix = "Status"
    _attr_unique_suffix = "status"

# -----------------------------------------------------------------------------
# ANCHOR - Global temperature difference sensor
# -----------------------------------------------------------------------------

class GlobalTempDiffSensor(ZoneSensorBase):
    """Global sensor for average temperature difference of all zones."""
    
    _attr_is_global = True
    _attr_unique_suffix = "temp_diff"
    _attr_name_suffix = "Temperature Difference"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_icon = "mdi:thermometer-alert"
    _attr_should_poll = False
       
    def __init__(self, hass, entry):
        super().__init__(hass, entry)
        self._attr_native_value = None

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        
        self._attr_native_value = 0.0       # start after reload with 0.0
        self.async_write_ha_state()

        self._unsub = async_dispatcher_connect(
            self.hass,
            f"{DOMAIN}_global_temp_diff_update",
            self._handle_temp_diff
        )

    async def async_will_remove_from_hass(self):
        """cleanup if entity is removed."""
        try:
            if getattr(self, "_unsub", None):
                self._unsub()
                self._unsub = None
        except Exception: 
            _LOGGER.error("Error removing dispatcher listener temp_diff")

    async def _handle_temp_diff(self, temperature):
        await self.async_set_temperature(temperature)
        
    async def async_set_temperature(self, temperature: float):
        """used by manager to set the temperature diff"""
        _LOGGER.debug(f"Setting temperature diff to {temperature}")
        old_value = self._attr_native_value     # old value
        self._attr_native_value = temperature   # new value
        self.async_write_ha_state()             # update state   
        
        # change state boiler if value changed
        old = float(old_value) if old_value not in (None, " ") else None
        if old is None or abs(old - temperature) >= 0.1:
            await self._change_mode_boiler(temperature)
          
    async def _change_mode_boiler(self, temperature: float) -> None:
        """ChangeMode Boiler."""