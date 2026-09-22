#!/usr/bin/env python3
"""
ZeroTier Business Network & SMB Share Healthcheck Probe for Home Assistant.
Monitors remote Windows PCs over ZeroTier:
  1. TCP Port 445 Reachability & Latency (avoids ICMP ping firewall blocks)
  2. Authenticated SMB Shared Drive Access (\\10.0.0.x\\d)
Publishes Home Assistant MQTT Auto-Discovery entities, connectivity states,
SMB health, and latency metrics.
"""

import os
import re
import sys
import time
import json
import uuid
import socket
import logging
import unicodedata
import paho.mqtt.client as mqtt

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)

# Configuration from Environment Variables
MQTT_BROKER = os.getenv("MQTT_BROKER", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "60"))
DEVICE_NAME = os.getenv("DEVICE_NAME", "Kazetko Business Network Monitor")
DEVICE_ID = "kazetko_zt_monitor"

TOPIC_BASE = "homeassistant"
AVAILABILITY_TOPIC = f"{TOPIC_BASE}/sensor/{DEVICE_ID}/status"

def slugify(text: str) -> str:
    """Convert text to a safe ASCII slug for MQTT topics and HA object IDs."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("utf-8")
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    return re.sub(r"[-\s]+", "_", text)

def load_targets():
    """
    Loads target configurations from environment variables.
    Supports either structured variables:
      TARGET_1_NAME=Restaurace
      TARGET_1_IP=10.0.0.7
      TARGET_1_SHARE=d
      TARGET_1_USER=Restaurace
      TARGET_1_PASS=secret
    Or comma-separated TARGETS string.
    """
    targets = []
    
    # 1. Check indexed target variables TARGET_1_..., TARGET_2_...
    idx = 1
    while True:
        ip = os.getenv(f"TARGET_{idx}_IP")
        if not ip:
            break
        name = os.getenv(f"TARGET_{idx}_NAME", f"PC_{idx}")
        share = os.getenv(f"TARGET_{idx}_SHARE", "d")
        user = os.getenv(f"TARGET_{idx}_USER", name)
        password = os.getenv(f"TARGET_{idx}_PASS", "")
        port = int(os.getenv(f"TARGET_{idx}_PORT", "445"))

        slug = slugify(f"kazetko_{name}")
        targets.append({
            "name": name,
            "ip": ip,
            "port": port,
            "share": share,
            "user": user,
            "password": password,
            "slug": slug
        })
        idx += 1

    # 2. Named specific targets if defined
    predefined = [
        ("RESTAURACE", "Restaurace", "10.0.0.7", "d"),
        ("SALONEK", "Salonek", "10.0.0.8", "d"),
        ("KANCELAR", "Kancelář", "10.0.0.4", "d")
    ]
    for key, def_name, def_ip, def_share in predefined:
        ip = os.getenv(f"TARGET_{key}_IP", def_ip if os.getenv(f"TARGET_{key}_PASS") else "")
        if ip:
            name = os.getenv(f"TARGET_{key}_NAME", def_name)
            share = os.getenv(f"TARGET_{key}_SHARE", def_share)
            user = os.getenv(f"TARGET_{key}_USER", name)
            password = os.getenv(f"TARGET_{key}_PASS", "")
            port = int(os.getenv(f"TARGET_{key}_PORT", "445"))
            slug = slugify(f"kazetko_{name}")
            
            # Avoid duplicates if already added by index
            if not any(t["ip"] == ip for t in targets):
                targets.append({
                    "name": name,
                    "ip": ip,
                    "port": port,
                    "share": share,
                    "user": user,
                    "password": password,
                    "slug": slug
                })

    # 3. Fallback default targets if none configured in env
    if not targets:
        default_defs = [
            ("Restaurace", "10.0.0.7", "d"),
            ("Salonek", "10.0.0.8", "d"),
            ("Kancelář", "10.0.0.4", "d")
        ]
        for name, ip, share in default_defs:
            targets.append({
                "name": name,
                "ip": ip,
                "port": 445,
                "share": share,
                "user": name,
                "password": "",
                "slug": slugify(f"kazetko_{name}")
            })

    return targets

def check_tcp_port(ip: str, port: int = 445, timeout: float = 2.5):
    """
    Checks TCP port liveness and measures socket connect latency in ms.
    Returns: (is_reachable: bool, latency_ms: float or None)
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    start_time = time.perf_counter()
    try:
        s.connect((ip, port))
        latency = (time.perf_counter() - start_time) * 1000.0
        s.close()
        return True, round(latency, 2)
    except (socket.timeout, socket.error, ConnectionRefusedError, OSError):
        return False, None

def check_smb_share(ip: str, share: str, user: str, password: str, timeout: int = 5):
    """
    Checks SMB shared folder access using smbclient (from smbprotocol).
    Verifies authentication and share access to \\\\ip\\share.
    Returns: (success: bool, status_message: str)
    """
    if not password:
        return True, "Port OK (No SMB Password configured)"

    try:
        import smbclient

        domain = ""
        actual_user = user
        if "\\" in user:
            domain, actual_user = user.split("\\", 1)
        elif "@" in user:
            actual_user, domain = user.split("@", 1)

        username_str = f"{domain}\\{actual_user}" if domain else actual_user

        # Register SMB session with credentials
        smbclient.register_session(
            server=ip,
            username=username_str,
            password=password,
            port=445,
            connection_timeout=timeout
        )

        # Test share access by listing root of share
        share_path = f"\\\\{ip}\\{share}"
        _ = smbclient.listdir(share_path)

        return True, "Mounted & Verified OK"
    except ImportError:
        return True, "Port 445 Open (smbprotocol package not loaded)"
    except Exception as e:
        err_msg = str(e)
        logging.warning(f"SMB check failed on {ip}\\{share}: {err_msg}")
        return False, f"SMB Error: {err_msg}"

def publish_discovery(client: mqtt.Client, targets):
    """Publishes Home Assistant MQTT discovery configs for all targets."""
    logging.info("Publishing Home Assistant MQTT discovery payloads...")

    device_info = {
        "identifiers": [DEVICE_ID],
        "name": DEVICE_NAME,
        "model": "ZeroTier & SMB Healthcheck Probe",
        "manufacturer": "Dakara IT Support",
        "sw_version": "2.1.0"
    }

    for t in targets:
        slug = t["slug"]
        name = t["name"]
        ip = t["ip"]
        share = t["share"]

        # 1. Binary Sensor: PC Reachability / Liveness (TCP 445)
        bin_sensor_topic = f"{TOPIC_BASE}/binary_sensor/{slug}_reachability/config"
        bin_sensor_payload = {
            "name": f"{name} Reachability",
            "unique_id": f"{slug}_reachability",
            "state_topic": f"{TOPIC_BASE}/binary_sensor/{slug}_reachability/state",
            "payload_on": "ON",
            "payload_off": "OFF",
            "device_class": "connectivity",
            "availability_topic": AVAILABILITY_TOPIC,
            "payload_available": "online",
            "payload_not_available": "offline",
            "device": device_info,
            "extra_state_attributes_topic": f"{TOPIC_BASE}/binary_sensor/{slug}_reachability/attributes"
        }
        client.publish(bin_sensor_topic, json.dumps(bin_sensor_payload), retain=True)

        # 2. Binary Sensor: SMB Share Status (\\ip\share)
        smb_sensor_topic = f"{TOPIC_BASE}/binary_sensor/{slug}_smb_share/config"
        smb_sensor_payload = {
            "name": f"{name} Shared Drive ({share.upper()}:)",
            "unique_id": f"{slug}_smb_share",
            "state_topic": f"{TOPIC_BASE}/binary_sensor/{slug}_smb_share/state",
            "payload_on": "ON",
            "payload_off": "OFF",
            "icon": "mdi:folder-network",
            "availability_topic": AVAILABILITY_TOPIC,
            "payload_available": "online",
            "payload_not_available": "offline",
            "device": device_info,
            "extra_state_attributes_topic": f"{TOPIC_BASE}/binary_sensor/{slug}_smb_share/attributes"
        }
        client.publish(smb_sensor_topic, json.dumps(smb_sensor_payload), retain=True)

        # 3. Sensor: Latency (ms)
        latency_sensor_topic = f"{TOPIC_BASE}/sensor/{slug}_latency/config"
        latency_sensor_payload = {
            "name": f"{name} Latency",
            "unique_id": f"{slug}_latency",
            "state_topic": f"{TOPIC_BASE}/sensor/{slug}_latency/state",
            "unit_of_measurement": "ms",
            "state_class": "measurement",
            "icon": "mdi:speedometer",
            "availability_topic": AVAILABILITY_TOPIC,
            "payload_available": "online",
            "payload_not_available": "offline",
            "device": device_info
        }
        client.publish(latency_sensor_topic, json.dumps(latency_sensor_payload), retain=True)

    logging.info(f"Published discovery configs for {len(targets)} PC target(s).")

def main():
    targets = load_targets()
    logging.info(f"Loaded {len(targets)} monitoring targets:")
    for t in targets:
        logging.info(f" - {t['name']} @ {t['ip']}:{t['port']} (Share: \\\\{t['ip']}\\{t['share']})")

    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{DEVICE_ID}_probe")
    except AttributeError:
        client = mqtt.Client(client_id=f"{DEVICE_ID}_probe", protocol=mqtt.MQTTv311)
    if MQTT_USER and MQTT_PASSWORD:
        client.username_pw_set(MQTT_USER, MQTT_PASSWORD)

    client.will_set(AVAILABILITY_TOPIC, payload="offline", retain=True, qos=1)

    def on_connect(c, userdata, flags, *args, **kwargs):
        # In paho-mqtt v1: (c, userdata, flags, rc)
        # In paho-mqtt v2: (c, userdata, flags, reason_code, properties)
        rc = args[0] if args else 0
        is_success = (rc == 0 or getattr(rc, "is_failure", False) is False)
        if is_success:
            logging.info("Connected to MQTT broker successfully.")
            c.publish(AVAILABILITY_TOPIC, "online", retain=True, qos=1)
            publish_discovery(c, targets)
        else:
            logging.error(f"MQTT connection failed with code: {rc}")

    client.on_connect = on_connect

    # Connect to broker
    while True:
        try:
            logging.info(f"Connecting to MQTT broker at {MQTT_BROKER}:{MQTT_PORT}...")
            client.connect(MQTT_BROKER, MQTT_PORT, keepalive=60)
            client.loop_start()
            break
        except Exception as e:
            logging.warning(f"MQTT connection error: {e}. Retrying in 10s...")
            time.sleep(10)

    # Main monitoring loop
    try:
        while True:
            for t in targets:
                slug = t["slug"]
                name = t["name"]
                ip = t["ip"]
                port = t["port"]
                share = t["share"]
                user = t["user"]
                password = t["password"]

                # 1. TCP Port 445 Reachability & Latency check
                is_online, latency = check_tcp_port(ip, port)

                reachability_state = "ON" if is_online else "OFF"
                client.publish(f"{TOPIC_BASE}/binary_sensor/{slug}_reachability/state", reachability_state, retain=True)

                if latency is not None:
                    client.publish(f"{TOPIC_BASE}/sensor/{slug}_latency/state", str(latency), retain=True)
                else:
                    client.publish(f"{TOPIC_BASE}/sensor/{slug}_latency/state", "None", retain=True)

                # 2. SMB Share check (if online)
                if is_online and password:
                    smb_ok, smb_msg = check_smb_share(ip, share, user, password)
                elif is_online:
                    smb_ok, smb_msg = True, "Port 445 reachable (password omitted)"
                else:
                    smb_ok, smb_msg = False, "Host unreachable (Port 445 closed/down)"

                smb_state = "ON" if smb_ok else "OFF"
                client.publish(f"{TOPIC_BASE}/binary_sensor/{slug}_smb_share/state", smb_state, retain=True)

                # Attributes
                now_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                reach_attrs = {
                    "ip_address": ip,
                    "target_name": name,
                    "tcp_port": port,
                    "latency_ms": latency if latency is not None else -1,
                    "last_checked": now_str
                }
                client.publish(f"{TOPIC_BASE}/binary_sensor/{slug}_reachability/attributes", json.dumps(reach_attrs), retain=True)

                smb_attrs = {
                    "share_path": f"\\\\{ip}\\{share}",
                    "user": user,
                    "status_message": smb_msg,
                    "last_checked": now_str
                }
                lat_display = f"{latency}ms" if latency is not None else "down"
                logging.info(f"[{name} ({ip})] Online: {reachability_state} ({lat_display}) | SMB (\\\\{ip}\\{share}): {smb_state} ({smb_msg})")

            time.sleep(CHECK_INTERVAL)
    except KeyboardInterrupt:
        logging.info("Stopping probe...")
    finally:
        client.publish(AVAILABILITY_TOPIC, "offline", retain=True, qos=1)
        client.loop_stop()
        client.disconnect()

if __name__ == "__main__":
    main()
