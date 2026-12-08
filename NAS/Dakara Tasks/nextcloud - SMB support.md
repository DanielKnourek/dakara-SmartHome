---
created: 2026-10-20T23:13
updated: 2026-10-20T23:15
tags:
  - truenas-scale
  - nextcloud
  - smb
  - task
status: Doing
depends_on:
  - "[[Dakara Tasks/write Docs v2 - Nextcloud/write Docs v2 - Nextcloud.md|write Docs v2 - Nextcloud]]"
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

# Nextcloud External Storage: Adding SMB / CIFS Support

## 1. Problem & Root Cause

In **Nextcloud Administration Settings → External storage**, the **External storage support** (`files_external`) app is enabled, but **`SMB / CIFS` is missing** from the **Add storage** dropdown (which only lists `FTP`, `Local`, `Nextcloud`, `OpenStack Object Storage`, `S3 Storage`, `SFTP`, and `WebDAV`).

> [!tip]- Picture reference
> ![[nextcloud-external-storage-missing-smb.png]]

### Why `php occ` Alone Cannot Install SMB Support
- **`php occ` only manages Nextcloud internal apps and configuration** — it cannot install Linux system libraries or compile PHP extensions.
- According to the [Nextcloud SMB/CIFS Documentation](https://docs.nextcloud.com/server/stable/admin_manual/configuration_files/external_storage/smb.html), Nextcloud hides the `SMB / CIFS` option unless the container has **at least one** of:
  1. **PHP `smbclient` extension (`php-smbclient` / PECL `smbclient`)** — *Recommended by Nextcloud* for native `libsmbclient` C bindings, much faster performance, and lower overhead.
  2. **`smbclient` CLI binary** — Debian package `smbclient` (used as fallback and required for certain command-line checks).
- The official `nextcloud:32.0.3` Docker image used in [[write Docs v2 - Nextcloud]] does **not** bundle `smbclient` or the PHP `smbclient` extension by default.

---

## 2. Implementation Tasks

- [x] Test or apply SMB packages in Nextcloud container (`smbclient`, `libsmbclient-dev`, PECL `smbclient`)
- [x] Update `nextcloud-deployment.yaml` `dockerfile_inline` so SMB support persists across container rebuilds/updates
- [ ] Redeploy Nextcloud via `sudo ~/deploy_app.py nextcloud --file /mnt/ssd-data0/app-data/nextcloud/deployment.yaml`
- [ ] Verify `SMB / CIFS` appears in **Administration settings → External storage** and mount target SMB share

---

## 3. Solution A: Persistent Setup in `deployment.yaml` (Recommended)

Because Dakara SmartHome v2 deploys Nextcloud via Docker Compose (`nextcloud-deployment.yaml`) with an inline Dockerfile (`build.dockerfile_inline`), we can add `smbclient`, `libsmbclient-dev`, and the `smbclient` PECL PHP extension directly next to `ffmpeg`.

### 3.1 Update `build.dockerfile_inline` in `deployment.yaml`

Edit `/mnt/ssd-data0/app-data/nextcloud/deployment.yaml` (and mirror in [[nextcloud-deployment.yaml]]):

```yaml
  nextcloud:
    # ...
    build:
      dockerfile_inline: |
        FROM nextcloud:32.0.3

        RUN apt-get update && apt-get install -y --no-install-recommends \
            ffmpeg \
            smbclient \
            libsmbclient-dev \
            && pecl install smbclient \
            && docker-php-ext-enable smbclient \
            && rm -rf /var/lib/apt/lists/*
      tags:
        - >-
          ix-nextcloud:32.0.3_fd53af28a2239d258a264acca185f6fd0671bc71b7fe731ff9844a66d0b54f6d
```

> [!NOTE] Quick Alternative (APT-only without PECL compilation)
> If you only want the `smbclient` binary without compiling the PECL module (slightly slower file browsing, but faster Docker build), simply adding `smbclient` to the existing `apt install` line is enough to unlock `SMB / CIFS` in the dropdown:
> ```dockerfile
> RUN apt install -y --no-install-recommends ffmpeg smbclient || { echo 'Failed to install packages. Exiting...'; exit 1; }
> ```

### 3.2 Redeploy Nextcloud on TrueNAS SCALE

```sh
# Edit the deployment file on TrueNAS host
sudo vim /mnt/ssd-data0/app-data/nextcloud/deployment.yaml

# Redeploy using deploy_app.py
sudo ~/deploy_app.py nextcloud \
  --file /mnt/ssd-data0/app-data/nextcloud/deployment.yaml \
  --icon https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/nextcloud.png
```

---

## 4. Solution B: Live Install in Running Container (Immediate / Temporary Test)

If you want to enable SMB immediately **without restarting or rebuilding** the Nextcloud container first (note: changes inside a running container are lost when the container is recreated):

```sh
# 1. Enter the running Nextcloud container as root on TrueNAS host
sudo docker exec -it ix-nextcloud-nextcloud-1 bash

# 2. Install smbclient + libsmbclient-dev and enable the PHP extension
apt-get update && apt-get install -y --no-install-recommends smbclient libsmbclient-dev
pecl install smbclient
docker-php-ext-enable smbclient

# 3. Reload Apache inside the container so PHP loads smbclient.so
apache2ctl graceful

# 4. Verify PHP module is loaded
php -m | grep smbclient
```

After running `apache2ctl graceful`, refresh `https://archive.dakara.stream/settings/admin/externalstorages` — **`SMB / CIFS`** will immediately appear in the **Add storage** dropdown.

---

## 5. Configuring SMB Shares (Web UI vs. `php occ` CLI)

### 5.1 Option 1: Via Nextcloud Web UI

> [!tip]- Picture reference
> ![[nextcloud-external-storage-smb-fields.png]]

> [!info]- Steps
> - Open [https://archive.dakara.stream/settings/admin/externalstorages](https://archive.dakara.stream/settings/admin/externalstorages)
> - Click **Add storage** → select **SMB / CIFS**
> - Map your Windows UNC path (`\\<Host>\<Share>\<Remote subfolder>`) into the individual fields (do **not** include `\\` or `/` in `Host` or `Share`).
>
> > [!note] Values
> >
> > | Field in UI | What to Enter | Example (TrueNAS Share) | Example (Windows VM / PC) |
> > | :--- | :--- | :--- | :--- |
> > | **Folder name** *(left)* | Name of the folder as it will appear in Nextcloud | `Scans` or `SMB` | `Pohoda` |
> > | **Authentication** | `Login and password` | `Login and password` | `Login and password` |
> > | **Host** *(required)* | IP address or hostname **only** (no `\\` or `smb://`) | `192.168.0.21` | `192.168.0.55` |
> > | **Share** *(required)* | Top-level SMB share name **only** (no slashes) | `Sdilene` | `d` or `PohodaData` |
> > | **Remote subfolder** | *(Optional)* Path inside the share (use `/` for nested dirs, or leave empty for root of share) | `Scans` or *empty* | *empty* |
> > | **Domain** | *(Optional)* Windows workgroup/domain (leave empty or `WORKGROUP`) | *empty* | *empty* (or `WORKGROUP`) |
> > | **Show hidden files** | Whether dotfiles / hidden SMB files are shown | Unchecked | Unchecked |
> > | **Case sensitive file system** | Keep **Checked** for Linux/TrueNAS ZFS shares (default `case=sensitive`); **Uncheck** for Windows NTFS shares | Checked (`true`) | Unchecked (`false`) |
> > | **Verify ACL access...** | Checks Windows ACLs before listing (leave unchecked unless using AD/NTFS per-user ACLs) | Unchecked | Unchecked |
> > | **Username / Password** | The SMB user credentials (`printer` / password) | `printer` / `***` | `printer` / `***` |
> > | **Available for** *(right, required)* | Check **All people** OR select specific groups/users (e.g., `family`, `admin`) | `family`, `admin` | `family`, `admin` |

---

### 5.2 Option 2: Via `php occ` CLI Commands

Once the PHP `smbclient` extension is active, you can inspect, create, and manage SMB external mounts using `occ` (the TrueNAS Nextcloud container provides `/usr/local/bin/occ` wrapper that automatically runs as `www-data`):

```sh
# Enter container (or run via: sudo docker exec -it ix-nextcloud-nextcloud-1 occ ...)
sudo docker exec -it ix-nextcloud-nextcloud-1 bash

# Ensure External Storage app is enabled
occ app:enable files_external

# List all existing external storage mounts
occ files_external:list

# Create a new SMB external mount via CLI
# Syntax: occ files_external:create <mount_point> smb password::password [options]
occ files_external:create "/SMB_Share" smb password::password \
  -c host="192.168.0.21" \
  -c share="Sdilene" \
  -c root="" \
  -c domain="WORKGROUP" \
  -c user="smb_username" \
  -c password="smb_password"

# Restrict mount to specific group(s) (use mount_id from files_external:list)
occ files_external:applicable --add-group="family" <mount_id>

# Verify connection & credentials for a mount ID
occ files_external:verify <mount_id>

# Listen for inotify SMB file changes (optional background listener)
occ files_external:notify -v <mount_id>
```

---

## 6. References
- [Nextcloud Admin Manual — SMB/CIFS External Storage](https://docs.nextcloud.com/server/stable/admin_manual/configuration_files/external_storage/smb.html)
- [Nextcloud Admin Manual — Configuring External Storage (CLI / `occ files_external`)](https://docs.nextcloud.com/server/stable/admin_manual/configuration_files/external_storage_configuration_gui.html)
- Internal Setup Docs: [[write Docs v2 - Nextcloud]]
