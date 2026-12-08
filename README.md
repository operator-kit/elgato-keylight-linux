# Key Lights for Linux

From this folder, run:

```sh
python3 keylights.py
```

Your browser opens the controller at http://127.0.0.1:9124. Leave the terminal running during the call. Press Ctrl+C afterward. Python 3's standard library is all you need.

The controller looks for lights on the local network when the page opens. Each light has its own power, brightness and color temperature controls. Opening the page reads the current settings without changing them.

If discovery misses a light, find its IP in your router's connected-device list and use the manual add form. The usual light port is 9123. Both the computer and the light need to be on a network that permits traffic between them. The controller remembers addresses in `~/.config/elgato-keylight/lights.json` (or under `$XDG_CONFIG_HOME`).

This version supports Wi-Fi models with Elgato's local HTTP API, including the original Key Light and Key Light Air. Models requiring paired TLS, including the Key Light Air MK.2, need a different protocol.

If your browser doesn't open, use the URL printed in the terminal. If the controller port is busy, run `python3 keylights.py --port 0` to choose a free port.
