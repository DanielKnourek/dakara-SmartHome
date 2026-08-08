---
created: 2026-08-02T01:30
updated: 2026-08-02T02:40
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
- TrueNAS version TrueNAS-SCALE-25.10.1 and above (or generic Docker with Compose).
- app-pool setup (`apps` user/group with UID/GID `568`).
- ZFS dataset `ssd-data1/projectzomboid-server` created and configured with appropriate permissions.

### resources
- Danixu project-zomboid-server-docker GitHub repository
  https://github.com/Danixu/project-zomboid-server-docker
- Docker Hub Image Page: danixu86/project-zomboid-dedicated-server
  https://hub.docker.com/r/danixu86/project-zomboid-dedicated-server

> [!NOTE]
> **Build 42 Multiplayer:** To run the Build 42 multiplayer version, set the `STEAMAPPBRANCH` environment variable to `unstable` in your `deployment.yaml`.

---

## Installation

### 1. Creating ZFS Dataset
Create the ZFS dataset on `ssd-data1` pool and configure the correct ownership and permissions:

```sh
sudo zfs create \
  -o acltype=posixacl \
  -o xattr=sa \
  -o atime=off \
  -o compression=lz4 \
  "ssd-data1/projectzomboid-server"

# Set ownership and permissions for the "apps" user and group (568:568)
sudo install -d -m 775 -o apps -g apps \
  /mnt/ssd-data1/projectzomboid-server \
  /mnt/ssd-data1/projectzomboid-server/data

# Ensure full write access for container processes (running as steam/1000)
sudo chmod -R 777 /mnt/ssd-data1/projectzomboid-server/data
sudo chown -R apps:apps /mnt/ssd-data1/projectzomboid-server
```

### 2. Compose File Configuration
Make sure the `deployment.yaml` file exists at `/mnt/ssd-data1/projectzomboid-server/deployment.yaml` and contains the configuration for Project Zomboid.

```sh
sudo touch /mnt/ssd-data1/projectzomboid-server/deployment.yaml
sudo chmod 660 /mnt/ssd-data1/projectzomboid-server/deployment.yaml

# Open and paste configuration
sudo vim /mnt/ssd-data1/projectzomboid-server/deployment.yaml
```

### 3. Deploying to TrueNAS SCALE
Deploy the application and register its custom web interface icon using the deployment helper utility:

```sh
sudo ~/deploy_app.py projectzomboid-server --file /mnt/ssd-data1/projectzomboid-server/deployment.yaml --icon https://cdn2.steamgriddb.com/icon_thumb/30999ce1f0a35aeff9a456e4487f9924.png
```

### 4. Configuring Server Settings
To customize your server name, admin password, RAM allocation, or sandbox settings:

1. Locate the configuration files inside the server data path:
   ```sh
   # Path: /mnt/ssd-data1/projectzomboid-server/data/Server/
   sudo vim /mnt/ssd-data1/projectzomboid-server/data/Server/DakaraZomboid.ini
   ```
2. Key Environment Variables supported by `danixu86/project-zomboid-dedicated-server`:
   - `ADMINUSERNAME`: Admin user name (default: `admin`).
   - `ADMINPASSWORD`: Admin password (mandatory at first startup).
   - `PASSWORD`: Server password required for all players joining the server.
   - `SERVERNAME`: Internal server profile name (e.g. `DakaraZomboid` - no spaces or special characters).
   - `DISPLAYNAME`: Server display name shown in the server browser (e.g. `"Dakara Project Zomboid Server"`).
   - `MEMORY` / `MIN_MEMORY` / `MAX_MEMORY`: Memory limits for JVM (e.g., `8192m`).
   - `PORT`: Primary game port (default: `16261`).
   - `UDPPORT`: Second UDP port for direct connection (default: `16262`).
   - `STEAMPORT1` / `STEAMPORT2`: Steam query ports (default: `8766` and `8767`).
   - `PUBLIC`: `true` to list in game browser, `false` for hidden.
   - `WORKSHOP_IDS`: Semicolon-separated list of Steam Workshop IDs (e.g. `3461263912;3077900375;2503622437;2686624983;2896041179`).
   - `MOD_IDS`: Semicolon-separated list of Mod IDs (e.g. `CleanHotBar;ChuckleberryFinnAlertSystem;SkillRecoveryJournal;SleepWithFriends;errorMagnifier`).
   - `STEAMAPPBRANCH`: Set to `unstable` for Build 42 multiplayer.
3. Restart the Docker container to apply environment or config changes:
   ```sh
   sudo docker restart projectzomboid-server
   ```

---

## Configuration Details
The server runs using `danixu86/project-zomboid-dedicated-server:latest`.

- **Game Ports:** `16261` (UDP - Primary game port), `16262` (UDP - 2nd game port)
- **Steam Ports:** `8766`, `8767` (UDP - Master server & browser queries)
- **RCON Port:** `27015` (TCP - Remote administration console)
- **Data Path:**
  - `/mnt/ssd-data1/projectzomboid-server/data` (mapped to `/home/steam/Zomboid` in the container for saves and configs)
- **User/Group:** Runs as UID `568` / GID `568` (`apps:apps`)
- **Memory Allocation:** Minimum 2GB (`MIN_MEMORY=2048m`), Heap 4GB (`MAX_MEMORY=4096m`), Container limit 8GB (`memory: 8192M`)

![[projectzomboid-deployment.yaml]]

---

## 🌐 Exposing Publicly via FRP Tunnel (Optional)

If you want to make your Project Zomboid server accessible over the public internet, you can tunnel the game traffic through the Oracle Cloud (OCI) VM using **FRP (Fast Reverse Proxy)**. 

> [!WARNING]
> For security reasons, we **only** forward the main game ports (`16261:16262/udp`) and Steam ports (`8766:8767/udp`). The RCON command console port (`27015/tcp`) is **not** forwarded and remains local-only.

### Step 1: Oracle VM Configuration (FRP Server)

SSH into your Oracle VM instance (`ubuntu@79.76.118.187`) and update the configs:

1. **Update `docker-compose.yml` / [[Dakara Tasks/write Docs v2 - public access/frps-deployment.yaml|frps-deployment.yaml]]:**
   Add ports `16261:16262/udp`, `8766/udp`, and `8767/udp` to the mapped ports of the `frps` service:
   ```yaml
   ports:
     - "7000:7000"
     - "25565:25565"         # Minecraft
     - "443:443"             # Web Ingress
     - "25520:25520/udp"     # Factorio Game (UDP)
     - "16261-16262:16261-16262/udp" # Project Zomboid Game Ports 1 & 2 (UDP)
     - "8766:8766/udp"       # Project Zomboid Steam Port 1
     - "8767:8767/udp"       # Project Zomboid Steam Port 2
   ```
2. **Open VM Host Firewall (UFW):**
   ```sh
   sudo ufw allow 16261:16262/udp
   sudo ufw allow 8766/udp
   sudo ufw allow 8767/udp
   ```
3. **Configure the OCI Security List in Oracle Console:**
   Add ingress rules to allow public incoming UDP traffic on ports `16261-16262`, `8766`, and `8767`:
   - **Source Type:** `CIDR`
   - **Source CIDR:** `0.0.0.0/0`
   - **IP Protocol:** `UDP`
   - **Destination Port Range:** `16261-16262, 8766-8767`
   - **Description:** `Project Zomboid Game & Steam Query Ports (FRP Ingress)`
4. **Restart FRP Server:**
   ```sh
   cd ~/frp
   docker compose down && docker compose up -d
   ```

### Step 2: TrueNAS Scale Configuration (FRP Client)

To add the proxy routing block for the game, edit your client configuration template and regenerate the configuration with 1Password:

1. **Add the proxy block to your [[Dakara Tasks/write Docs v2 - public access/frpc.toml|frpc.toml]] template:**
   ```toml
   [[proxies]]
   name = "zomboid-game1"
   type = "udp"
   localIP = "192.168.0.21"
   localPort = 16261
   remotePort = 16261

   [[proxies]]
   name = "zomboid-game2"
   type = "udp"
   localIP = "192.168.0.21"
   localPort = 16262
   remotePort = 16262

   [[proxies]]
   name = "zomboid-steam-1"
   type = "udp"
   localIP = "192.168.0.21"
   localPort = 8766
   remotePort = 8766

   [[proxies]]
   name = "zomboid-steam-2"
   type = "udp"
   localIP = "192.168.0.21"
   localPort = 8767
   remotePort = 8767
   ```

2. **Regenerate and secure your config on TrueNAS Scale:**
   Run the 1Password secret injection command:
   ```sh
   # Run the secret injection (change directory and generate populated config in one line)
   cd ~/dakara-SmartHome/NAS/"Dakara Tasks/write Docs v2 - public access" && op inject -f -i "frpc.toml" -o "frpc.secret.toml"
   sudo cp frpc.secret.toml /mnt/ssd-data0/app-data/frp/frpc.toml
   sudo chmod 660 /mnt/ssd-data0/app-data/frp/frpc.toml
   sudo chown apps:apps /mnt/ssd-data0/app-data/frp/frpc.toml
   ```

3. **Restart the FRP Client:**
   ```sh
   sudo docker restart frpc
   ```

### Step 3: SRV DNS Record Setup (Optional - Direct Hostname Connection)

Players can join your Project Zomboid server using `public.dakara.stream:16261` or directly via IP/hostname in the server browser. You can also configure an A record or CNAME pointing `play.zomboid.dakara.stream` to `public.dakara.stream`.
