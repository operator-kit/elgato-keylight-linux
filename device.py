"""Local HTTP client for Wi-Fi Elgato Key Lights."""

import http.client
import json


class DeviceError(OSError):
    """The light could not be contacted or returned an unexpected response."""


def _request(host, port, path, payload=None):
    connection = http.client.HTTPConnection(host, port, timeout=2.5)
    headers = {"Accept": "application/json"}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    try:
        connection.request("PUT" if body else "GET", path, body=body, headers=headers)
        response = connection.getresponse()
        if not 200 <= response.status < 300:
            raise DeviceError(f"{host}:{port} returned HTTP {response.status}.")
        raw = response.read(65537)
        if len(raw) > 65536:
            raise DeviceError(f"Oversized response from {host}:{port}.")
        if not raw and payload is not None:
            return None
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise DeviceError(f"Unexpected response from {host}:{port}.")
        return data
    except DeviceError:
        raise
    except (OSError, http.client.HTTPException, UnicodeError, ValueError) as exc:
        raise DeviceError(f"Could not read the Key Light at {host}:{port} ({exc}).") from exc
    finally:
        connection.close()


def _state(data):
    try:
        light = data["lights"][0]
        on = light["on"]
        brightness = light["brightness"]
        temperature = light["temperature"]
    except (KeyError, IndexError, TypeError) as exc:
        raise DeviceError("The device did not return a Key Light state.") from exc
    if (type(on) not in (int, bool) or on not in (0, 1)
            or type(brightness) not in (int, float) or not 0 <= brightness <= 100
            or type(temperature) is not int or not 143 <= temperature <= 344):
        raise DeviceError("The device returned invalid Key Light settings.")
    # Round to the nearest 50 K to account for the firmware's reciprocal units.
    return {"on": bool(on), "brightness": round(brightness),
            "kelvin": 50 * round(20000 / temperature)}


def read_light(host, port):
    return _state(_request(host, port, "/elgato/lights"))


def update_light(host, port, changes):
    if not isinstance(changes, dict) or not changes:
        raise ValueError("Provide at least one light setting.")
    if changes.keys() - {"on", "brightness", "kelvin"}:
        raise ValueError("Unknown light setting.")
    patch = {}
    if "on" in changes:
        if type(changes["on"]) is not bool:
            raise ValueError("Power must be true or false.")
        patch["on"] = int(changes["on"])
    if "brightness" in changes:
        value = changes["brightness"]
        if type(value) is not int or not 1 <= value <= 100:
            raise ValueError("Brightness must be a whole number from 1 to 100.")
        patch["brightness"] = value
    if "kelvin" in changes:
        value = changes["kelvin"]
        if type(value) is not int or not 2900 <= value <= 7000:
            raise ValueError("Color temperature must be a whole number from 2900 to 7000 K.")
        patch["temperature"] = max(143, min(344, round(1_000_000 / value)))
    data = _request(host, port, "/elgato/lights", {"numberOfLights": 1, "lights": [patch]})
    return read_light(host, port) if data is None else _state(data)


def read_name(host, port):
    try:
        data = _request(host, port, "/elgato/accessory-info")
    except DeviceError:
        return None
    for key in ("displayName", "productName"):
        name = data.get(key)
        if isinstance(name, str) and name.strip():
            return name.strip()
    return None
