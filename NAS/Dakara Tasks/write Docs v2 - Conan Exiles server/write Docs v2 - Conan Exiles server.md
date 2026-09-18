---
created: 2026-08-08T02:30
updated: 2026-08-08T02:30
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
- System Sysctl `vm.max_map_count` set to `262144` (System -> Advanced -> Sysctl).
- app-pool setup (`apps` user/group with UID/GID `568`).
- ZFS dataset `ssd-data1/conanexiles-server` created and configured with appropriate permissions.

### resources
- melle2 conanexiles-ds GitHub repository
  https://github.com/melle2/conanexiles-ds
- Docker Hub Image Page: melle2/conanexiles-ds
  https://hub.docker.com/r/melle2/conanexiles-ds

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
  "ssd-data1/conanexiles-server"

# Set ownership and permissions for container access (UID/GID 7100:7100 used by melle2 image)
sudo install -d -m 775 -o apps -g apps \
  /mnt/ssd-data1/conanexiles-server \
  /mnt/ssd-data1/conanexiles-server/game \
  /mnt/ssd-data1/conanexiles-server/config

# Grant full write permissions for container process (conanexiles user 7100:7100)
sudo chmod -R 777 /mnt/ssd-data1/conanexiles-server/game /mnt/ssd-data1/conanexiles-server/config
sudo chown -R 7100:7100 /mnt/ssd-data1/conanexiles-server/game /mnt/ssd-data1/conanexiles-server/config
```

### 2. Compose File Configuration
Make sure the `deployment.yaml` file exists at `/mnt/ssd-data1/conanexiles-server/deployment.yaml` and contains the configuration for Conan Exiles.

```sh
sudo touch /mnt/ssd-data1/conanexiles-server/deployment.yaml
sudo chmod 660 /mnt/ssd-data1/conanexiles-server/deployment.yaml

# Open and paste configuration
sudo vim /mnt/ssd-data1/conanexiles-server/deployment.yaml
```

### 3. Deploying to TrueNAS SCALE
Deploy the application and register its custom web interface icon using the deployment helper utility:

```sh
sudo ~/deploy_app.py conanexiles-server --file /mnt/ssd-data1/conanexiles-server/deployment.yaml --icon https://cdn2.steamgriddb.com/icon_thumb/6f2fed8e626e7d1238e8d15a3104a42b.png
```

### 4. Configuring Server Settings
To customize your server name, server password, or admin settings:

1. Environment variables supported by `melle2/conanexiles-ds`:
   - `GAME_INSTANCE_NAME`: Internal server instance profile name (**Mandatory!** e.g. `DakaraConan`).
   - `GAME_SERVER_NAME`: Display name shown in the server browser (e.g. `"Dakara Conan Exiles Server"`).
   - `GAME_SERVER_PASSWORD`: Password required for players joining the server (e.g. `kokos`).
   - `GAME_UE5`: Set to `'true'` to use the updated Unreal Engine 5 server executable.
   - `GAME_MOD_IDS`: Comma-separated list of Steam Workshop Mod IDs (e.g. `11111,22222,33333`).
   - `GAME_UPDATE`: `true` to auto-update server binaries on startup.
   - `GAME_UPDATE_MODS`: `true` to auto-update mods on startup.
   - `TZ`: Server timezone (e.g. `Europe/Berlin`).
2. Config files are stored in `/mnt/ssd-data1/conanexiles-server/config/`:
   ```sh
   # Path: /mnt/ssd-data1/conanexiles-server/config/Saved/Config/WindowsServer/ServerSettings.ini
   sudo vim /mnt/ssd-data1/conanexiles-server/config/Saved/Config/WindowsServer/ServerSettings.ini
   ```
3. Restart the Docker container to apply environment or config changes:
   ```sh
   sudo docker restart conanexiles-server
   ```

---

## Configuration Details
The server runs using `melle2/conanexiles-ds:latest`.

- **Game Ports:** `7777` (UDP - Primary game port), `7778` (UDP - Peer / Direct connect port)
- **Steam Query Port:** `27015` (UDP - Steam server browser query)
- **RCON Port:** `25575` (TCP - Local remote console port, not forwarded to public tunnel)
- **Data Paths:**
  - `/mnt/ssd-data1/conanexiles-server/game` (mapped to `/conanexiles` in container for game installation binaries)
  - `/mnt/ssd-data1/conanexiles-server/config` (mapped to `/conanexiles_config` in container for saved world database and INI configs)
- **User/Group:** Container runs internally as UID `7100` / GID `7100` (`conanexiles:conanexiles`)
- **Memory Limit:** Recommended 16GB RAM limit in Compose (`16384M`)

![[conanexiles-deployment.yaml]]

---

## 🌐 Exposing Publicly via FRP Tunnel (Optional)

If you want to make your Conan Exiles server accessible over the public internet, you can tunnel the game traffic through the Oracle Cloud (OCI) VM using **FRP (Fast Reverse Proxy)**. 

> [!WARNING]
> Ensure both game UDP ports (`7777/udp` and `7778/udp`) and the Steam query port (`27015/udp`) are forwarded to allow players to see and join the server.

### Step 1: Oracle VM Configuration (FRP Server)

SSH into your Oracle VM instance (`ubuntu@79.76.118.187`) and update the configs:

1. **Update `docker-compose.yml` / [[Dakara Tasks/write Docs v2 - public access/frps-deployment.yaml|frps-deployment.yaml]]:**
   Add ports `7777-7778/udp` and `27015/udp` to the mapped ports of the `frps` service:
   ```yaml
   ports:
     - "7000:7000"
     - "25565:25565"         # Minecraft
     - "443:443"             # Web Ingress
     - "25520:25520/udp"     # Factorio Game (UDP)
     - "16261-16262:16261-16262/udp" # Project Zomboid Game Ports 1 & 2 (UDP)
     - "7777-7778:7777-7778/udp" # Conan Exiles Game Ports 1 & 2 (UDP)
     - "27015:27015/udp"     # Conan Exiles / Steam Query Port (UDP)
   ```
2. **Open VM Host Firewall (UFW / iptables):**
   ```sh
   sudo ufw allow 7777:7778/udp
   sudo ufw allow 27015/udp
   ```
3. **Configure the OCI Security List in Oracle Console:**
   Add ingress rules to allow public incoming UDP traffic on ports `7777-7778` and `27015`:
   - **Source Type:** `CIDR`
   - **Source CIDR:** `0.0.0.0/0`
   - **IP Protocol:** `UDP`
   - **Destination Port Range:** `7777-7778, 27015`
   - **Description:** `Conan Exiles Game & Steam Query Ports (FRP Ingress)`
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
   name = "conan-game1"
   type = "udp"
   localIP = "192.168.0.21"
   localPort = 7777
   remotePort = 7777

   [[proxies]]
   name = "conan-game2"
   type = "udp"
   localIP = "192.168.0.21"
   localPort = 7778
   remotePort = 7778

   [[proxies]]
   name = "conan-steam"
   type = "udp"
   localIP = "192.168.0.21"
   localPort = 27015
   remotePort = 27015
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

### Step 3: Direct Hostname / Server Browser Connection

Players can join your Conan Exiles server directly in the Steam / Conan server browser or by entering `public.dakara.stream:7777` in Direct Connect!
