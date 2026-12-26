# /config/custom_components/heatzone/websocket_api.py

import logging
import voluptuous as vol
from homeassistant.components import mqtt, websocket_api
from homeassistant.core import callback

from .const import PREFIX_TOPIC

_LOGGER = logging.getLogger(__name__)


async def async_setup_ws_api(hass):
    """Register HeatZone WebSocket API commands."""
    websocket_api.async_register_command(hass, handle_subscribe_profile)


# Own command, because "mqtt/subscribe" is reserved for administrators.
# It only gives access to the heating profiles.
@websocket_api.websocket_command({
    vol.Required("type"): "heatzone/subscribe_profile",
    vol.Required("topic"): str,
})
@websocket_api.async_response
async def handle_subscribe_profile(hass, connection, msg):
    """Forward the MQTT messages of one profile to the frontend."""
    topic = msg["topic"].lower()
    name = topic.removeprefix(PREFIX_TOPIC)
    if not topic.startswith(PREFIX_TOPIC) or not name or any(c in name for c in "+#/"):
        connection.send_error(msg["id"], "invalid_topic", "Invalid profile topic")
        return

    @callback
    def _forward(message):
        connection.send_message(websocket_api.event_message(
            msg["id"], {"topic": message.topic, "payload": message.payload}))

    # confirm first, retained messages arrive right after subscribing
    connection.send_result(msg["id"])
    connection.subscriptions[msg["id"]] = await mqtt.async_subscribe(
        hass, f"{topic}/+", _forward, qos=1)