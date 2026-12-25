# /config/custom_components/heatzone/config_flow.py
from __future__ import annotations
import voluptuous as vol
from typing import Any
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.util import slugify
import homeassistant.helpers.config_validation as cv
from .const import *
import logging

_LOGGER = logging.getLogger(__name__)

class HeatzoneConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for HeatZone Hub."""
    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Initiales Setup des Hubs."""
        if user_input is not None:
            return self.async_create_entry(
                title=user_input.get("name", "HeatZone"),
                data={
                    "name": "HeatZone",
                    "mqtt_host": user_input.get("mqtt_host", MQTT_HOST),
                    "mqtt_port": user_input.get("mqtt_port", MQTT_PORT),
                    "mqtt_websocket_port": user_input.get("mqtt_websocket_port", MQTT_WEBSOCKET_PORT),
                    "mqtt_user": user_input.get("mqtt_user", MQTT_USER),
                    "mqtt_password": user_input.get("mqtt_password", MQTT_PASSWORD),
                },
                options={"zones": {}}
            )

        schema = vol.Schema({
            vol.Required("mqtt_host", default=MQTT_HOST): str,
            vol.Optional("mqtt_port", default=MQTT_PORT): int,
            vol.Optional("mqtt_websocket_port", default=MQTT_WEBSOCKET_PORT): int,
            vol.Optional("mqtt_user", default=MQTT_USER): str,
            vol.Optional("mqtt_password"): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        })
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Startet den OptionsFlow."""
        return HeatzoneOptionsFlow()


class HeatzoneOptionsFlow(config_entries.OptionsFlow):
    """Options flow: Zonen und MQTT verwalten."""

    def __init__(self):
        """Initialisierung ohne Property-Konflikt."""
        self._current_zone_id = None

    def _get_zone_schema(self, zone_data: dict = None) -> vol.Schema:
        """Hilfsmethode für das Zonen-Formular."""
        d = zone_data or {}
        return vol.Schema({
            vol.Optional("window_entities", default=d.get("window_entities", [])): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="binary_sensor", device_class=["window", "door"], multiple=True)
            ),
            # Hier vol.Maybe verwenden:
            vol.Optional("temperature_entity", description={"suggested_value": d.get("temperature_entity")}):
                selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", device_class="temperature")
                ),
            vol.Optional("humidity_entity", description={"suggested_value": d.get("humidity_entity")}):
                selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="sensor", device_class="humidity")
                ),
            vol.Required("climate_entities", description={"suggested_value": d.get("climate_entities", [])}): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="climate", multiple=True)
            ),
        })

    async def async_step_init(self, user_input=None):
        """Hauptmenü des OptionsFlows."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["add_zone", "edit_zone", "mqtt_settings"]
        )

    async def async_step_add_zone(self, user_input=None):
        """Neue Zone hinzufügen."""
        errors = {}
        if user_input is not None and not user_input.get("climate_entities"):
            errors["climate_entities"] = "climate_required"
        elif user_input is not None:
            user_input = dict(user_input)
            name = user_input.pop("name")
            # German umlauts first, slugify would turn "ä" into "a"
            z_id = slugify(name.lower().replace('ä', 'ae').replace('ö', 'oe')
                           .replace('ü', 'ue').replace('ß', 'ss'))

            options = dict(self.config_entry.options)
            zones = dict(options.get("zones", {}))

            if z_id in zones or z_id == GLOBAL_DEVICE_ID:
                errors["name"] = "zone_exists"
            else:
                zones[z_id] = {"name": name, **user_input}
                options["zones"] = zones
                _LOGGER.debug(f"Zonen Optionen nach Hinzufügen: {options}")
                return self.async_create_entry(title="", data=options)

        schema = vol.Schema({vol.Required("name"): str}).extend(self._get_zone_schema().schema)
        # keep the entered values if the form is shown again
        schema = self.add_suggested_values_to_schema(schema, user_input or {})
        return self.async_show_form(step_id="add_zone", data_schema=schema, errors=errors)

    async def async_step_edit_zone(self, user_input=None):
        """Zone zum Editieren über ein Dropdown auswählen."""
        # Daten frisch holen
        zones = self.config_entry.options.get("zones", {})
        
        if not zones:
            return self.async_abort(reason="no_zones")
        
        if user_input is not None:
            # Hier speichern wir die ID der gewählten Zone
            self._current_zone_id = user_input["zone_id"]
            return await self.async_step_configure_zone()
        
        # Erstelle die Liste für den Selector: [{value: "id", label: "Name"}, ...]
        select_options = [
            {"value": z_id, "label": z_data["name"]} 
            for z_id, z_data in zones.items()
        ]
        
        return self.async_show_form(
            step_id="edit_zone",
            data_schema=vol.Schema({
                vol.Required("zone_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=select_options,
                        mode=selector.SelectSelectorMode.DROPDOWN, # Oder .LIST
                        translation_key="zones" # Optional für Übersetzungen
                    )
                )
            })
        )

    async def async_step_configure_zone(self, user_input=None):
        """Bestehende Zone bearbeiten."""
        # 1. Wir kopieren die Optionen
        options = dict(self.config_entry.options)
        
        # 2. Wir kopieren das Zonen-Verzeichnis
        zones = dict(options.get("zones", {}))
        
        # 3. Die aktuellen Daten dieser Zone
        zone_data = zones.get(self._current_zone_id, {})

        errors = {}
        if user_input is not None and not user_input.get("climate_entities"):
            errors["climate_entities"] = "climate_required"
        elif user_input is not None:
            # 4. WICHTIG: Ein komplett neues Dictionary für diese Zone erstellen!
            # Das verhindert die Referenz-Gleichheit und triggert den Reload.
            updated_zone = dict(zone_data)
            updated_zone.update(user_input)

            # a cleared field is missing in user_input: remove the old value
            for key in ("temperature_entity", "humidity_entity"):
                if key not in user_input:
                    updated_zone.pop(key, None)
            
            # 5. Die Zone ohne Filterung (inkl. None-Werten) zurückschreiben
            zones[self._current_zone_id] = updated_zone
            options["zones"] = zones
            
            _LOGGER.info("Speichere Zonen-Konfiguration für %s", self._current_zone_id)
            
            # 6. Dies löst den Update-Listener in der __init__.py aus
            return self.async_create_entry(title="", data=options)

        return self.async_show_form(
            step_id="configure_zone",
            data_schema=self._get_zone_schema(user_input or zone_data),
            errors=errors,
            description_placeholders={"zone_name": zone_data.get("name")}
        )
        
    async def async_step_mqtt_settings(self, user_input=None):
        """MQTT-Konfiguration bearbeiten."""
        if user_input is not None:
            # MQTT Daten liegen in 'data', nicht in 'options'
            new_data = dict(self.config_entry.data)
            new_data.update(user_input)
            
            # Update der 'data' Sektion des ConfigEntries
            self.hass.config_entries.async_update_entry(self.config_entry, data=new_data)
            
            # OptionsFlow muss immer einen Entry für 'options' zurückgeben (auch wenn unverändert)
            return self.async_create_entry(title="", data=self.config_entry.options)

        d = self.config_entry.data
        schema = vol.Schema({
            vol.Required("mqtt_host", default=d.get("mqtt_host", MQTT_HOST)): str,
            vol.Required("mqtt_port", default=d.get("mqtt_port", MQTT_PORT)): int,
            vol.Optional("mqtt_websocket_port", default=d.get("mqtt_websocket_port", MQTT_WEBSOCKET_PORT)): int,
            vol.Optional("mqtt_user", default=d.get("mqtt_user", MQTT_USER)): str,
            vol.Optional("mqtt_password"): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        })
        return self.async_show_form(step_id="mqtt_settings", data_schema=schema)