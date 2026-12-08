---
created: 2026-12-08T02:33
updated: 2026-12-08T02:33
tags:
  - task
status: In progress
depends_on: []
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

## Requirements
- TrueNAS version TrueNAS-SCALE-25.10.1 and above (or Docker with Compose).
- `apps` user/group with UID/GID `568`.
- Official **GT: New Horizons 2.9.2 (Java 17–26)** server pack downloaded and extracted into `/mnt/ssd-data1/minecraft-gtnh2/FeedTheBeast`.
- ZFS datasets created:
  - `ssd-data1/minecraft-gtnh2` (main server files, included in ZFS snapshots/replication)
  - `ssd-data1/minecraft-gtnh2/backups` (separate dataset for ServerUtilities world backup zips, excluded from ZFS snapshots/replication)
  - `ssd-data1/minecraft-gtnh2/logs` (separate dataset for server logs, excluded from ZFS snapshots/replication)

### Resources
- GTNH Official Downloads: https://downloads.gtnewhorizons.com/ServerPacks/
- GTNH Wiki (Server Setup): https://wiki.gtnewhorizons.com/wiki/Server_Setup
- `itzg/minecraft-server` Docs (`TYPE=CUSTOM`): https://docker-minecraft-server.readthedocs.io/en/latest/types-and-platforms/server-types/custom/
- Related ZFS backup exclusion fix: [[fix - minecraft GTNH zfs snapshots]]

---

## Installation

### 1. Creating ZFS Datasets, Extracting Server Files & Fixing Permissions
Create both ZFS datasets on the `ssd-data1` pool (if not already created in the TrueNAS UI), extract the official GTNH server pack into `./FeedTheBeast/`, and ensure `apps:apps` (`568:568`) has write permissions:

```sh
# Main dataset (snapshotted / replicated)
sudo zfs create \
  -o acltype=posixacl \
  -o xattr=sa \
  -o atime=off \
  -o compression=lz4 \
  "ssd-data1/minecraft-gtnh2"

# Separate dataset for in-game ServerUtilities backups (exclude from ZFS snapshots/replication)
sudo zfs create \
  -o acltype=posixacl \
  -o xattr=sa \
  -o atime=off \
  -o compression=lz4 \
  "ssd-data1/minecraft-gtnh2/backups"

# Separate dataset for server logs (exclude from ZFS snapshots/replication)
sudo zfs create \
  -o acltype=posixacl \
  -o xattr=sa \
  -o atime=off \
  -o compression=lz4 \
  "ssd-data1/minecraft-gtnh2/logs"

# Extract official GTNH server zip into FeedTheBeast/
cd /mnt/ssd-data1/minecraft-gtnh2
unzip GT_New_Horizons_2.9.2_Server_Java_17-26.zip -d ./FeedTheBeast/

# Ensure ownership and group-write permissions for apps (568:568)
# (Unzipped files owned by lantean:apps with 755/644 need write access for the container)
# Subfolder for crash-reports inside the excluded logs dataset
sudo install -d -m 775 -o apps -g apps /mnt/ssd-data1/minecraft-gtnh2/logs/crash-reports

sudo chown -R apps:apps /mnt/ssd-data1/minecraft-gtnh2/FeedTheBeast /mnt/ssd-data1/minecraft-gtnh2/backups /mnt/ssd-data1/minecraft-gtnh2/logs
sudo chmod -R g+rwX /mnt/ssd-data1/minecraft-gtnh2/FeedTheBeast /mnt/ssd-data1/minecraft-gtnh2/backups /mnt/ssd-data1/minecraft-gtnh2/logs
```

> [!NOTE]
> **How `backups` is linked without custom ZFS mountpoints:**
> ServerUtilities stores its periodic world backup zips in `./backups/` (`/data/backups` inside the container, configured via `serverutilities/serverutilities.cfg`).
> Instead of overriding the ZFS `mountpoint` property (which TrueNAS UI flags as non-standard), the Compose file mounts `/mnt/ssd-data1/minecraft-gtnh2/backups` directly onto `/data/backups` inside the container.
> In TrueNAS **Data Protection → Periodic Snapshot Tasks / Replication Tasks**, make sure `ssd-data1/minecraft-gtnh2/backups` and `ssd-data1/minecraft-gtnh2/logs` are excluded (either non-recursive snapshots on `ssd-data1/minecraft-gtnh2` or explicitly added to the Exclude list).

### 2. Compose File Configuration

#### 2.1 Generate populated config on your PC (1Password `op inject`)
Run the secret injection on your PC to generate the gitignored `minecraft-gtnh2-deployment.env.yaml` file (matched by `*.env*` in `.gitignore`):

```sh
cd "NAS/Dakara Tasks/write Docs v2 - minecraft-gtnh2" && op inject -f -i "minecraft-gtnh2-deployment.yaml" -o "minecraft-gtnh2-deployment.env.yaml"
```

#### 2.2 Create and paste config on TrueNAS (SSH)
Make sure the `deployment.yaml` file exists at `/mnt/ssd-data1/minecraft-gtnh2/deployment.yaml`, then open it and paste the contents of `minecraft-gtnh2-deployment.env.yaml`:

```sh
sudo touch /mnt/ssd-data1/minecraft-gtnh2/deployment.yaml
sudo chmod 660 /mnt/ssd-data1/minecraft-gtnh2/deployment.yaml

# Open and paste configuration from minecraft-gtnh2-deployment.env.yaml
sudo vim /mnt/ssd-data1/minecraft-gtnh2/deployment.yaml
```

### 3. Deploying to TrueNAS SCALE
Deploy the Custom App and set its icon using `deploy_app.py`:

```sh
sudo ~/deploy_app.py minecraft-gtnh2 --file /mnt/ssd-data1/minecraft-gtnh2/deployment.yaml --icon https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/minecraft.png
```

	---

## Configuration Details
Based on the [[write Docs v2 - integratedmc|integratedmc]] setup, adapted for the **official pre-extracted GTNH 2.9.2 (Java 17–26)** server pack:

- **Image:** `ghcr.io/itzg/minecraft-server:java25` (recommended by GTNH for 2.9.2; supports Java 17–26)
- **Server Launcher (No CurseForge):**
  - `TYPE: CUSTOM`
  - `CUSTOM_SERVER: /data/lwjgl3ify-forgePatches.jar`
  - `JVM_OPTS: '-Dfml.readTimeout=180 @java9args.txt'`
- **World:** `LEVEL: RisenFromAshes`, `SEED: RisenFromAshes`, `LEVEL_TYPE: rwg2_continents`
- **Memory & CPU:** `MEMORY: 6G` JVM heap, container limit `8192M` RAM and `4` CPUs
- **Watchdog:** `MAX_TICK_TIME: '-1'` to prevent crash-loops during heavy GTNH mod loading or chunk generation
- **Healthcheck:** `start_period: 300s` (GTNH takes several minutes on first boot)
- **Ports:**
  - Game Port: `25535` (TCP) — matches existing FRP tunnel (`minecraft-java` in [[Dakara Tasks/write Docs v2 - public access/frpc.toml|frpc.toml]] forwarding `25535 -> 25565`)
  - RCON Port: `25575` (TCP, local-only)
- **Volumes:**
  - `/mnt/ssd-data1/minecraft-gtnh2/FeedTheBeast:/data`
  - `/mnt/ssd-data1/minecraft-gtnh2/backups:/data/backups`
  - `/mnt/ssd-data1/minecraft-gtnh2/logs:/data/logs`
  - `/mnt/ssd-data1/minecraft-gtnh2/logs/crash-reports:/data/crash-reports`

![[minecraft-gtnh2-deployment.yaml]]

---

## 🌐 Public Access via FRP Tunnel
Your existing FRP client config ([[Dakara Tasks/write Docs v2 - public access/frpc.toml|frpc.toml]]) already forwards `192.168.0.21:25535` to `public.dakara.stream:25565`:

```toml
[[proxies]]
name = "minecraft-java"
type = "tcp"
localIP = "192.168.0.21"
localPort = 25535
remotePort = 25565
```

> [!WARNING]
> Because `minecraft-gtnh2` uses the same host ports (`25535` and `25575`) as `minecraft-integratedmc`, make sure only one Minecraft server is running at a time (or change the host port mapping if you want both running simultaneously).

---

## Troubleshooting
- **Server fails to start with `java9args.txt` not found:** Verify `/mnt/ssd-data1/minecraft-gtnh2/FeedTheBeast/java9args.txt` and `lwjgl3ify-forgePatches.jar` exist directly inside `FeedTheBeast/` (not nested in another subfolder).
- **Permission denied on startup:** Run `sudo chown -R apps:apps /mnt/ssd-data1/minecraft-gtnh2/FeedTheBeast /mnt/ssd-data1/minecraft-gtnh2/backups` and `sudo chmod -R g+rwX ...`.
- **Container marked `unhealthy` on first launch:** GTNH 2.9.2 loads hundreds of mods and generates spawn chunks on first boot. Check live progress with `sudo docker logs -f <container_name>`.
- **Verify backups go to the right dataset:** Once the server is running and a ServerUtilities backup triggers (or after running `/backup start` via RCON), confirm zip files appear in `/mnt/ssd-data1/minecraft-gtnh2/backups` and NOT inside the `ssd-data1/minecraft-gtnh2` parent dataset snapshots.
