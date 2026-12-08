# Keylight Studio for Linux

Control Elgato Key Lights from a browser on your Linux desktop. Each light has its own power button, brightness slider (1–100%), and color temperature slider (2900–7000 K). The controller talks directly to lights already connected to your network. It runs locally and uses Python 3’s standard library.

![Keylight Studio showing two connected lights, LEFT and MK.2 RIGHT, each with a power button and sliders for brightness and color temperature.](docs/controller.png)

## Quick start

Connect your computer to the same local network as your lights, then run these commands in a terminal.

```sh
git clone https://github.com/operator-kit/elgato-keylight-linux.git
cd elgato-keylight-linux
python3 keylights.py
```

Your browser opens at [127.0.0.1:9124](http://127.0.0.1:9124). Give discovery a few seconds. Each light appears with its current settings. Drag a slider and release it to apply the change to that light. For a warmer light, move **Color temperature** to the left.

Keep the terminal open while using the controller. Press **Ctrl+C** to stop it. To use it again, run `python3 keylights.py` from the cloned folder.

## Compatible lights

| Model | Support |
| --- | --- |
| Key Light (20GAK9901) | Discovery, state reads, and brightness updates verified on hardware. |
| Key Light MK.2 (20GAK9902, full-size) | Discovery, state reads, and brightness updates verified on hardware. |
| Key Light Air (original) | Uses the same local HTTP API. Hardware verification is pending. |
| Key Light Air MK.2 | Unsupported. This model requires a paired TLS connection. |

## If a light is missing

1. Check that the light has power and is already connected to Wi-Fi. Click **Discover lights** to scan again.
2. Find the light’s address in your router’s connected-device list. Click **+ Add by IP**, enter the address or hostname, and leave the port blank to use the light’s default port, `9123`.
3. If manual connection also fails, check whether your guest Wi-Fi or router isolates devices. To test connectivity, open `http://LIGHT_IP:9123/elgato/lights` from the Linux machine, replacing `LIGHT_IP` with the light’s address. A compatible light returns JSON with its current settings.

Discovery uses Avahi when available and falls back to IPv4 multicast DNS. The controller remembers light addresses in `~/.config/elgato-keylight/lights.json`, or under `$XDG_CONFIG_HOME/elgato-keylight/` when set.

## Launch options and scripting

| Command | When to use it |
| --- | --- |
| `python3 keylights.py --no-browser` | Start the controller and open the printed URL yourself. |
| `python3 keylights.py --port 0` | Let Linux choose an available browser port if 9124 is busy. |

You can also read light states and change settings from a script on the same computer. See the [local API reference](docs/api.md).
