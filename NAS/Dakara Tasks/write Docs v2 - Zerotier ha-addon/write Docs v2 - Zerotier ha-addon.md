---
created: 2026-09-18T20:30
updated: 2026-09-22T16:45
tags:
  - task
status: Done
depends_on:
  - "[[Dakara Tasks/write Docs v2 - HomeAssistant/write Docs v2 - HomeAssistant.md|write Docs v2 - HomeAssistant]]"
dependency_completion: 100%

---
```meta-bind
INPUT[listSuggester(
	optionQuery(#task)
):depends_on]
```

```dataviewjs
const {update} = this.app.plugins.plugins["metaedit"].api;
const result = {result: {}};
await dv.view('_Assets/Scripts/dv-StatusCategoryUtils', result);
update('dependency_completion', `${result.result}%`, dv.current().file.path)
```
```dataviewjs
// 1. Get all tasks from the current page that are NOT completed
let tasks = dv.current().file.tasks.where(t => !t.completed);

// 2. Check if there are any tasks found
if (tasks.length > 0) {
    // Optional: Add a header so you know what this list is
    dv.header(3, "To Do");
    
    // 3. Render the list
    dv.taskList(tasks);
}
```
---

## Overview

This task integrates an isolated **ZeroTier Node & SMB/Network Healthcheck Probe** into the `ha-addons` (`home-assistant-addons`) Docker Compose stack on TrueNAS SCALE.

The probe monitors the reachability and shared drive availability of business computers over ZeroTier (`10.0.0.0/23` via `10.147.20.1`):
1. **Restaurace (`10.0.0.7`):** TCP Port 445 reachability + `\\10.0.0.7\d` shared drive.
2. **Salonek (`10.0.0.8`):** TCP Port 445 reachability + `\\10.0.0.8\d` shared drive.
3. **Kancelář (`10.0.0.4`):** TCP Port 445 reachability + `\\10.0.0.4\d` shared drive.

Status, latency, and drive health are published automatically to **Home Assistant via MQTT Discovery**.

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                             TrueNAS SCALE Host                              │
│                                                                             │
│   ┌────────────────────────── ha-addons ────────────────────────────────┐   │
│   │                                                                     │   │
│   │   ┌──────────────┐         ┌────────────────────────────────────┐   │   │
│   │   │  mosquitto   │         │       ha-addons-zerotier           │   │   │
│   │   │ (MQTT Broker)│◄───┐    │  (ZeroTier Client /dev/net/tun)    │   │   │
│   │   └──────▲───────┘    │    │                ▲                   │   │   │
│   │          │            │    └────────────────┼───────────────────┘   │   │
│   │          │            │                     │ (network_mode: service)│  │
│   │          │            │    ┌────────────────┴───────────────────┐   │   │
│   │          │            └────┤       ha-addons-zt-monitor         │   │   │
│   │          │  (MQTT Event)   │ (TCP 445 & SMB \\ip\d Health Check)│   │   │
│   │          │                 └────────────────────────────────────┘   │   │
│   └──────────┼──────────────────────────────────────────────────────────┘   │
│              │ (addons docker network)                                      │
│   ┌──────────┴───────────────┐                                              │
│   │      home-assistant      │                                              │
│   │   (Auto-Created Entities)│                                              │
│   └──────────────────────────┘                                              │
└───────────────────────────────────────────────────────┬─────────────────────┘
                                                        │ ZeroTier UDP 9993
                                                        ▼
                                       ┌──────────────────────────────────┐
                                       │      Kazetko Business Network    │
                                       │  10.147.20.0/24 (Overlay)        │
                                       │  10.0.0.0/23 (Managed Route)     │
                                       │                                  │
                                       │  - 10.0.0.7 (Restaurace \\d)     │
                                       │  - 10.0.0.8 (Salonek \\d)        │
                                       │  - 10.0.0.4 (Kancelář \\d)       │
                                       └──────────────────────────────────┘
```

---

## 1. Architectural Decisions

### 1.1 Why Two Microservices (`network_mode: service:zerotier`) vs. Single Monolithic Container?
- **Official Image Stability:** The official `zerotier/zerotier:latest` image is a compiled minimal C binary container without Python 3 or SMB libraries.
- **Tunnel Resilience:** If Python or the monitoring script restarts or throws an exception, the ZeroTier tunnel **never disconnects** and does not need to renegotiate with root servers.
- **No Build / Startup Latency:** Using `network_mode: "service:zerotier"` shares the exact same network stack and ZeroTier virtual interface (`zt...`) as a single pod, with zero routing penalty.

### 1.2 Healthcheck Mechanism (Why TCP Port 445 + SMB instead of ICMP Ping)
- Windows Defender Firewall blocks ICMP Ping requests by default on many private networks.
- Testing **TCP Port 445 (SMB)** confirms the Windows PC is powered on, awake, and its network stack is responsive.
- Testing **Authenticated SMB TreeConnect (`\\10.0.0.x\d`)** verifies that the storage drive `D:\` is accessible and functional.

---

## 2. Requirements & 1Password Credentials

- **ZFS Dataset:** `ssd-data0/app-data/home-assistant/kazetko-monitor`
- **1Password Secret References:**
  - ZeroTier Network ID: `"op://Kazetko/nbkr5ngsxfotdwdxvitzaloeoy/zerotier KazetkoNetwork id"`
  - Mosquitto Password: `"op://Private/dakara mosquitto/password"`
  - ZigBee2MQTT Password: `"op://Private/dakara ZigBee2MQTT/password"`
  - Restaurace:
    - User: `"op://Kazetko/Kazetko - RESTAURACE/username"`
    - Password: `"op://Kazetko/Kazetko - RESTAURACE/password"`
  - Salonek:
    - User: `"op://Kazetko/Kazetko - Salonek/username"`
    - Password: `"op://Kazetko/Kazetko - Salonek/password"`
  - Kancelář:
    - User: `"op://Kazetko/nbkr5ngsxfotdwdxvitzaloeoy/username"`
    - Password: `"op://Kazetko/nbkr5ngsxfotdwdxvitzaloeoy/password"`

---

## 3. Installation & Deployment Steps

### 3.1 Create ZFS Dataset & Storage Directories
Create the dedicated child dataset under `home-assistant` and set permissions for `apps:apps` (`568:568`):

```sh
sudo zfs create \
  -o acltype=posixacl \
  -o xattr=sa \
  -o atime=off \
  -o compression=lz4 \
  "ssd-data0/app-data/home-assistant/kazetko-monitor"

sudo install -d -m 776 -o apps -g apps \
  /mnt/ssd-data0/app-data/home-assistant/kazetko-monitor \
  /mnt/ssd-data0/app-data/home-assistant/kazetko-monitor/zerotier-data \
  /mnt/ssd-data0/app-data/home-assistant/kazetko-monitor/scripts
```

### 3.2 Place the Probe Script (`kazetko_monitor.py`)
Copy `kazetko_monitor.py` into `/mnt/ssd-data0/app-data/home-assistant/kazetko-monitor/scripts/kazetko_monitor.py` on the TrueNAS host:

```sh
sudo vim /mnt/ssd-data0/app-data/home-assistant/kazetko-monitor/scripts/kazetko_monitor.py
# (Paste contents of kazetko_monitor.py)

sudo chown -R apps:apps /mnt/ssd-data0/app-data/home-assistant/kazetko-monitor/scripts
sudo chmod 755 /mnt/ssd-data0/app-data/home-assistant/kazetko-monitor/scripts/kazetko_monitor.py
```

Probe script reference:
![[kazetko_monitor.py]]

### 3.3 Prepare Deployment Compose File
The upgraded `ha-addons` compose file includes `mosquitto`, `zigbee2mqtt`, `zerotier`, and `zt-monitor`.

```sh
# On local machine, inject 1Password secrets
cd "NAS/Dakara Tasks/write Docs v2 - Zerotier ha-addon"
op inject -f -i "_Attachments/ha-addons-deployment.yaml" -o "_Attachments/ha-addons-deployment.env.yaml"
```

Create and write the deployment file on the TrueNAS host:

```sh
sudo touch /mnt/ssd-data0/app-data/mosquitto/deployment.yaml
sudo chmod 660 /mnt/ssd-data0/app-data/mosquitto/deployment.yaml

# Paste the generated ha-addons-deployment.env.yaml
sudo vim /mnt/ssd-data0/app-data/mosquitto/deployment.yaml
```

Compose template reference:
![[ha-addons-deployment.yaml]]

### 3.4 Deploy Application
Deploy the updated stack using the custom `deploy_app.py` script:

```sh
sudo ~/deploy_app.py home-assistant-addons \
  --file /mnt/ssd-data0/app-data/mosquitto/deployment.yaml \
  --icon https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/zerotier.png
```

### 3.5 Authorize Node in ZeroTier Central
1. Open the [ZeroTier Central Console](https://my.zerotier.com/).
2. Locate the newly joined member (Dakara `ha-addons-zerotier`).
3. Check the **Auth** checkbox to approve the node.
4. Verify that the node receives an IP on `10.147.20.0/24`.

---

## 4. Home Assistant Entities & Automations

### 4.1 Auto-Discovered Entities
The probe automatically creates the following entities under **Settings → Devices & Services → MQTT → Kazetko Business Network Monitor**:

- `binary_sensor.kazetko_restaurace_reachability` (PC Online / Offline via TCP 445)
- `binary_sensor.kazetko_restaurace_smb_share` (Drive `D:\` Accessible `ON` / `OFF`)
- `sensor.kazetko_restaurace_latency` (Round-trip time in `ms`)
- *(Same for Salonek and Kancelář)*

### 4.2 Example Home Assistant Automation: Early Warning Alert

```yaml
alias: "Alert: Business PC / Shared Drive Offline"
description: "Send push notification when a business machine or shared drive stops responding"
trigger:
  - platform: state
    entity_id:
      - binary_sensor.kazetko_restaurace_reachability
      - binary_sensor.kazetko_salonek_reachability
      - binary_sensor.kazetko_kancelar_reachability
      - binary_sensor.kazetko_restaurace_smb_share
      - binary_sensor.kazetko_salonek_smb_share
      - binary_sensor.kazetko_kancelar_smb_share
    to: "off"
    for:
      minutes: 10
condition: []
action:
  - service: notify.notify
    data:
      title: "⚠️ Business Node Alert"
      message: >-
        {{ trigger.to_state.name }} has gone offline or is inaccessible over ZeroTier.
      data:
        push:
          sound: "critical"
mode: single
```

---

## 5. Troubleshooting & Diagnostics

```sh
# View ZeroTier CLI status inside container
sudo docker exec -it ha-addons-zerotier zerotier-cli status
sudo docker exec -it ha-addons-zerotier zerotier-cli listnetworks

# View probe monitoring logs
sudo docker logs -f ha-addons-zt-monitor

# Test manual TCP 445 socket probe from container
sudo docker exec -it ha-addons-zerotier nc -zv 10.0.0.7 445
```

