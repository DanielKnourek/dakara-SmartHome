---ccccreated: 2024-01-17T18:21
updated: 2024-01-17T18:42
tags:
  - task
status: Done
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

- **TrueNAS SCALE** version `TrueNAS-SCALE-25.10.1` and above (or generic Docker with Compose).
- App-pool centralized storage dataset configured on `ssd-data0` (specifically `/mnt/ssd-data0/app-data/tailscale`).
- Custom CLI deployment script `deploy_app.py` in the host home directory (`~/deploy_app.py`).
- Active **1Password CLI (`op`)** on the machine generating/injecting secrets.

---

## 1. Architectural & Routing Blueprint

Tailscale is configured as a **Subnet Router** and **Exit Node** running in host network mode (`network_mode: host`) to allow seamless remote access to the entire home network (`192.168.0.0/23`).

### 1.1 The Routing Conflict (Local Accessibility Issue)
- **The Problem:** In a typical containerized setup, running Tailscale in host networking mode with `--accept-routes=true` causes Tailscale to add a route for `192.168.0.0/23` pointing to the `tailscale0` interface on the host itself. Because this route has a higher priority/lower metric than the direct route for the physical network interface (`bond0`), the host routes its own subnet traffic into the virtual Tailscale interface, blackholing/looping local packets and cutting off local connectivity.
- **The Solution:** By setting `--accept-routes=false` in `TS_EXTRA_ARGS`, we prevent the host server from accepting/installing subnet routes from the Tailnet. The host continues to route traffic destined for `192.168.0.0/23` via its physical interface (`bond0`), keeping the server fully accessible locally.
- **DNS Hijack Prevention:** We set `TS_ACCEPT_DNS: 'false'` to prevent Tailscale from overwriting `/etc/resolv.conf` on the TrueNAS host. This guarantees that host name resolution continues to use the local DNS setup and prevents DNS-induced server isolation if Tailscale is offline.

### 1.2 Direct Local Connection Priority
- When a client device is connected to the home LAN physically (e.g., via home Wi-Fi), it receives local routes directly with high priority. The client's operating system and Tailscale client intelligently route local LAN traffic (`192.168.0.0/23`) directly over the physical network adapter rather than tunneling it through Tailscale, maximizing bandwidth and minimizing latency.
- When the client is remote (out-of-network), it uses the Tailscale subnet route through `dakara-stream` to access local resources.

---

## 2. Installation & Setup

### 2.1 ZFS Dataset Creation
Create the state dataset on `ssd-data0` for Tailscale persistent configuration:

```sh
sudo zfs create \
  -o acltype=posixacl \
  -o xattr=sa \
  -o atime=off \
  -o compression=lz4 \
  "ssd-data0/app-data/tailscale"

# Set ownership and permissions for the "apps" user and group (568:568)
sudo install -d -m 770 -o apps -g apps \
  /mnt/ssd-data0/app-data/tailscale
```

### 2.2 Credentials Setup (1Password Injection)
The template `tailscale-deployment.yaml` references the Tailscale Auth Key stored in 1Password. To generate the final deployment file with the active credentials:

```sh
# On local machine, navigate to the task directory and inject secrets from 1Password
cd "Dakara Tasks/write Docs v2 - TailscaleVPN" && op inject -f -i "tailscale-deployment.yaml" -o "tailscale-deployment.env.yaml"
```

### 2.3 Creating Deployment File on Server
Prepare the configuration file directly on the TrueNAS SCALE host:

```sh
sudo touch /mnt/ssd-data0/app-data/tailscale/deployment.yaml
sudo chmod 660 /mnt/ssd-data0/app-data/tailscale/deployment.yaml

# Copy and paste the contents of the generated tailscale-deployment.env.yaml file
sudo vim /mnt/ssd-data0/app-data/tailscale/deployment.yaml
```

### 2.4 Compose File Template
For reference, here is the template configuration (`tailscale-deployment.yaml`):

![[tailscale-deployment.yaml]]

### 2.5 Deploying to TrueNAS SCALE
Run the deployment script directly on the TrueNAS SCALE host:

```sh
sudo ~/deploy_app.py tailscale --file /mnt/ssd-data0/app-data/tailscale/deployment.yaml --icon https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/tailscale.png
```

---

## 3. Post-Deployment Configuration

After deployment, you must authorize the subnet route and exit node in the Tailscale Admin Console:

1. **Log in** to your [Tailscale Admin Console](https://login.tailscale.com/admin/machines).
2. Locate the new device named `dakara-stream` (or the configured `TS_HOSTNAME`).
3. Click the three dots menu next to the device and select **Edit route settings**.
4. Enable the following routes:
   - **`192.168.0.0/23`** (Subnet Route)
   - **`Exit node`** (Optional, to route all traffic through home internet)
5. Approve the route settings.
