---
created: 2026-11-25T19:15
updated: 2026-11-25T19:15
tags:
  - task
status: In progress
depends_on:
  - "[[Dakara Tasks/write Docs v2.md|write Docs v2]]"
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
Setup and troubleshooting documentation for connecting a local Windows Docker CLI context (`dakara-fast`) to the remote Docker daemon on TrueNAS Scale (`dakara`, `192.168.0.21`) over an SSH socket-forwarding tunnel (`Connect-DockerDakara`).

### Checklist
- [ ] Add Post-Init script in TrueNAS Web UI (`System → Advanced Settings → Init/Shutdown Scripts`) with `setfacl -m u:lantean:rw /var/run/docker.sock`
- [ ] Run `sudo setfacl -m u:lantean:rw /var/run/docker.sock` once on Dakara for the current uptime
- [ ] Verify `docker ps` works from Windows using `Connect-DockerDakara`
- [ ] Sync `Connect-DockerDakara` / `Disconnect-DockerDakara` to PowerShell 7 profile (`Documents\PowerShell\Microsoft.PowerShell_profile.ps1`) and prevent port `23750` collisions with `Connect-DockerRemote`

---

## Why `usermod -aG docker lantean` Breaks on TrueNAS Scale

### Symptom
When running `docker ps` with context `dakara-fast` (`tcp://localhost:23750`), Docker fails with:
```text
error during connect: Get "http://localhost:23750/v1.56/containers/json": read tcp [::1]:...->[::1]:23750: wsarecv: An existing connection was forcibly closed by the remote host.
```
And running `docker ps` directly on Dakara as `lantean` returns:
```text
permission denied while trying to connect to the Docker daemon socket at unix:///var/run/docker.sock
```

### Root Cause in TrueNAS Scale Middleware
1. **`docker` (`GID 999`) is locked out of the TrueNAS Web UI:**
   In `/usr/lib/python3/dist-packages/middlewared/plugins/account_/constants.py`, TrueNAS Scale (Goldeye `25.10.1`) restricts which built-in OS groups can have members modified via the UI or API:
   ```python
   ALLOWED_BUILTIN_GIDS = {
       14,   # ftp -- required for FTP access
       544,  # builtin_administrators
       545,  # builtin_users
       568,  # apps
       951,  # truenas_readonly_administrators
       952,  # truenas_sharing_administrators
   }
   ```
   Because `docker` (`GID 999`) is a built-in group not in `ALLOWED_BUILTIN_GIDS`, TrueNAS marks it `immutable: True`, hides it from **Credentials → Users → Edit User → Auxiliary Groups**, and rejects API modifications (`"docker: membership of this builtin group may not be altered"`).

2. **TrueNAS overwrites `/etc/group` on boot and on any Web UI user/group save:**
   Whenever TrueNAS boots or any user/group is saved in the Web UI, middleware runs `etc.generate 'user'` (`/usr/lib/python3/dist-packages/middlewared/etc_files/group.mako`), regenerating `/etc/group` strictly from the TrueNAS SQLite database (`/data/freenas-v1.db`). Any manual `sudo usermod -aG docker lantean` edit is wiped out (`docker:x:999:`).

---

## TrueNAS-Native Solution (`Init/Shutdown Scripts` + `setfacl`)

Instead of modifying `/etc/group`, grant `lantean` read/write access directly on `/var/run/docker.sock` via a POSIX ACL (`setfacl`) managed by TrueNAS **Init/Shutdown Scripts**:

### 1. Persist Across Reboots & Upgrades in TrueNAS Web UI
Navigate to **System → Advanced Settings → Init/Shutdown Scripts → Add**:
- **Description:** `Grant lantean access to Docker socket`
- **Type:** `Command`
- **Command:**
  ```sh
  setfacl -m u:lantean:rw /var/run/docker.sock
  ```
- **When:** `Post Init`
- **Enabled:** `true`
- **Timeout:** `10`

### 2. Apply Immediately (Current Boot)
Run once in an SSH session on Dakara so no reboot is required:
```sh
sudo setfacl -m u:lantean:rw /var/run/docker.sock

# Verify ACL
getfacl /var/run/docker.sock
```

> [!TIP] Why `setfacl` is better than `usermod -aG docker lantean`
> - **Survives Web UI account edits:** Editing users/groups in TrueNAS regenerates `/etc/group`, not `/var/run/docker.sock`.
> - **Stored in TrueNAS config DB:** Included in standard TrueNAS configuration backups.
> - **Immediate effect:** Does not require logging out or restarting existing `sshd` sessions.

---

## Windows Client Setup (`Connect-DockerDakara`)

### PowerShell Profile Functions
Defined in `C:\Users\Daniel\Documents\WindowsPowerShell\Microsoft.PowerShell_profile.ps1` (and can be sourced from `C:\Users\Daniel\Documents\PowerShell\Microsoft.PowerShell_profile.ps1` for PowerShell 7):

```powershell
function Connect-DockerDakara {
    $tunnel = Get-NetTCPConnection -LocalPort 23750 -ErrorAction SilentlyContinue
    if (-not $tunnel) {
        Write-Host "Starting SSH tunnel to remote Docker on Dakara (192.168.0.21) in the background..." -ForegroundColor Cyan
        Start-Process ssh -ArgumentList "-N -L 23750:/var/run/docker.sock lantean@192.168.0.21" -WindowStyle Hidden
        Start-Sleep -Seconds 2
    } else {
        Write-Host "SSH tunnel is already running." -ForegroundColor Green
    }
    
    # Create the fast context if it doesn't exist
    $contextExists = docker context ls | Select-String "dakara-fast"
    if (-not $contextExists) {
        docker context create dakara-fast --docker "host=tcp://localhost:23750" | Out-Null
    }

    Write-Host "Switching Docker context to dakara-fast..." -ForegroundColor Cyan
    docker context use dakara-fast
}

function Disconnect-DockerDakara {
    Write-Host "Switching Docker context back to default..." -ForegroundColor Cyan
    docker context use default
    
    $process = Get-NetTCPConnection -LocalPort 23750 -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess
    if ($process) {
        Write-Host "Closing SSH tunnel..." -ForegroundColor Cyan
        Stop-Process -Id $process -Force -ErrorAction SilentlyContinue
    }
}
```

### Usage
```powershell
Connect-DockerDakara
docker ps
Disconnect-DockerDakara
```
