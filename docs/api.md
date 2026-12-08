# Local controller API

Start `python3 keylights.py` and use the loopback URL printed in the terminal. The examples below use the default controller port, `9124`. For requests with a JSON body, send the header `Content-Type: application/json`.

## Find a light and set its brightness

```sh
controller=http://127.0.0.1:9124
curl -fsS -X POST "$controller/api/discover" | python3 -m json.tool
```

Copy the `id` from the light you want to adjust. The ID is specific to the light’s host and port. Use the ID in the update URL.

```sh
light_id='paste-the-id-here'
curl -fsS -H 'Content-Type: application/json' \
  -d '{"brightness":35}' "$controller/api/light/$light_id"
```

The response contains the light’s reported state. Send only the settings you want to change.

## Endpoints

| Method and path | Request | Response |
| --- | --- | --- |
| `GET /api/lights` | No body | Reads the current state of remembered lights. Returns `{"lights":[...]}`. |
| `POST /api/discover` | No body required | Discovers lights, saves their addresses, and returns `{"lights":[...]}` including previously remembered entries. |
| `POST /api/add` | `{"host":"192.0.2.10"}` with optional numeric `port` (default `9123`) | Reads the device and remembers its address on success. Returns `{"light":{...}}`. |
| `POST /api/light/{id}` | One or more of `on` (boolean), `brightness` (integer, 1–100), and `kelvin` (integer, 2900–7000) | Applies the supplied settings and returns `{"light":{...}}`. |

A reachable light has `id`, `name`, `host`, `port`, `on`, `brightness`, and `kelvin` fields. Color temperature is reported to the nearest 50 K. When a remembered device is offline, its list entry includes an `error` string in place of its settings. Other lights remain available in the same response.

Failed requests return `{"error":"..."}`. An invalid setting returns HTTP 400, an unknown light ID returns 404, and a failed connection during an add or update returns 502.
