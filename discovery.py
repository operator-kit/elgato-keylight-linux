"""Find Elgato lights using Avahi, or IPv4 multicast DNS when Avahi is absent."""

import ipaddress
import json
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import time


SERVICE = (b"_elg", b"_tcp", b"local")
MDNS = ("224.0.0.251", 5353)


def _avahi():
    try:
        proc = subprocess.run(
            ["avahi-browse", "--parsable", "--resolve", "--terminate", "_elg._tcp"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3, check=False,
        )
        output = proc.stdout
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or b""
    except OSError:
        return []

    found = {}
    for line in output.splitlines():
        fields = line.split(b";")
        if len(fields) < 9 or fields[0] != b"=" or fields[2] != b"IPv4":
            continue
        try:
            address = str(ipaddress.IPv4Address(fields[7].decode("ascii")))
            port = int(fields[8])
            if not 1 <= port <= 65535:
                continue
            name = re.sub(rb"\\(\d{3})", lambda m: bytes([int(m[1])]), fields[3])
        except (ValueError, UnicodeError):
            continue
        found[address, port] = dict(host=address, port=port, name=name.decode("utf8", "replace"))
    return list(found.values())


def _browse_system_bus():
    """Use the host Avahi daemon when its CLI tools are absent."""
    import dbus
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib

    bus = dbus.SystemBus(mainloop=DBusGMainLoop())
    service = "org.freedesktop.Avahi"
    server = dbus.Interface(bus.get_object(service, "/"), service + ".Server")
    found = {}

    def resolved(interface, protocol, name, kind, domain, hostname, family, host, port, txt, flags):
        found[str(host), int(port)] = dict(
            host=str(host), port=int(port), name=str(name),
            txt=[bytes(item).decode("utf8", "replace") for item in txt],
        )

    def added(interface, protocol, name, kind, domain, flags):
        server.ResolveService(
            interface, protocol, name, kind, domain, 0, 0,
            reply_handler=resolved, error_handler=lambda exc: None,
        )

    # Subscribe before creating the browser so that cached advertisements arrive.
    bus.add_signal_receiver(added, "ItemNew", service + ".ServiceBrowser", service)
    server.ServiceBrowserNew(-1, 0, "_elg._tcp", "local", 0)
    loop = GLib.MainLoop()
    GLib.timeout_add(2500, loop.quit)
    loop.run()
    return list(found.values())


def _system_avahi():
    # Keep GLib's main loop isolated from HTTP request threads. The distribution
    # interpreter can load host D-Bus bindings even when the app is in a venv.
    python = "/usr/bin/python3"
    if not Path(python).is_file():
        python = sys.executable
    try:
        proc = subprocess.run(
            [python, str(Path(__file__).resolve()), "--avahi-dbus"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=4, check=False,
        )
        return json.loads(proc.stdout) if proc.returncode == 0 else []
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def _name(data, offset):
    """Read DNS labels, following backwards compression pointers."""
    labels = []
    end = None
    visited = set()
    length = 0
    while offset < len(data) and offset not in visited:
        visited.add(offset)
        size = data[offset]
        offset += 1
        if size == 0:
            return tuple(labels), end or offset
        if size & 0xC0 == 0xC0 and offset < len(data):
            if end is None:
                end = offset + 1
            offset = ((size & 63) << 8) | data[offset]
            continue
        length += size + 1
        if size > 63 or offset + size > len(data) or length > 255:
            break
        labels.append(data[offset:offset + size])
        offset += size
    raise ValueError("Invalid DNS name")


def _records(data):
    _, flags, questions, answers, authorities, additional = struct.unpack_from("!6H", data)
    if not flags & 0x8000 or flags & 0xF:
        return
    offset = 12
    for _ in range(questions):
        _, offset = _name(data, offset)
        offset += 4
    for _ in range(answers + authorities + additional):
        labels, offset = _name(data, offset)
        kind, cls, ttl, size = struct.unpack_from("!HHIH", data, offset)
        offset += 10
        end = offset + size
        if end > len(data):
            raise ValueError("Truncated DNS record")
        if ttl and cls & 0x7FFF == 1:
            if kind == 12 or (kind == 33 and size >= 7):
                target, consumed = _name(data, offset if kind == 12 else offset + 6)
                if consumed == end:
                    port = struct.unpack_from("!H", data, offset + 4)[0] if kind == 33 else 0
                    yield labels, kind, (target, port)
            elif kind == 1 and size == 4:
                yield labels, kind, socket.inet_ntoa(data[offset:end])
        offset = end


def _key(labels):
    return tuple(part.lower() for part in labels)


def _query(sock, labels, kind):
    wire_name = b"".join(bytes([len(part)]) + part for part in labels) + b"\0"
    header = struct.pack("!6H", 1, 0, 1, 0, 0, 0)
    # An ephemeral source port requests a legacy unicast mDNS response.
    sock.sendto(header + wire_name + struct.pack("!HH", kind, 1), MDNS)


def _multicast():
    instances, services, addresses = {}, {}, {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        deadline = time.monotonic() + 2.4
        next_query = 0
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= next_query:
                _query(sock, SERVICE, 12)
                for instance in instances:
                    if instance not in services:
                        _query(sock, instance, 33)
                    else:
                        target, _ = services[instance]
                        if target not in addresses:
                            _query(sock, target, 1)
                next_query = now + 0.6
            sock.settimeout(max(0.001, min(next_query, deadline) - time.monotonic()))
            try:
                packet, _ = sock.recvfrom(65535)
            except socket.timeout:
                continue
            try:
                for labels, kind, value in _records(packet):
                    key = _key(labels)
                    if kind == 12 and key == SERVICE:
                        target, _ = value
                        if len(target) == 4 and _key(target[1:]) == SERVICE:
                            instances[_key(target)] = target[0].decode("utf8", "replace")
                    elif kind == 33 and len(key) == 4 and key[1:] == SERVICE:
                        target, port = value
                        if port:
                            services[key] = (_key(target), port)
                    elif kind == 1:
                        addresses[key] = value
            except (ValueError, struct.error):
                continue
    found = {}
    for instance, name in instances.items():
        if instance in services:
            target, port = services[instance]
            if target in addresses:
                host = addresses[target]
                found[host, port] = dict(host=host, port=port, name=name)
    return list(found.values())


def discover():
    """Return dictionaries with each advertised name, IPv4 host and port."""
    devices = _avahi() or _system_avahi()
    if devices:
        return devices
    try:
        return _multicast()
    except OSError:
        return []


if __name__ == "__main__" and sys.argv[1:] == ["--avahi-dbus"]:
    print(json.dumps(_browse_system_bus()))
