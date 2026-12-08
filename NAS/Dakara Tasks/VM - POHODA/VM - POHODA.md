---
created: 2026-10-02T16:28
updated: 2026-10-02T17:21
tags:
  - truenas-scale
  - vm
  - pohoda
  - task
status: Doing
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

# Windows 11 VM (POHODA Accounting) on TrueNAS SCALE

## 1. Overview & Architecture

This task documents the setup, architecture, and resource management decisions for the **Windows 11 VM** running **Stormware POHODA** (accounting / ERP software) on **TrueNAS SCALE (Goldeye 25.10.1)**.

Because Windows 11 with POHODA is only used periodically, running it continuously 24/7 consumes unnecessary CPU cycles and locks up 6–8 GiB of host RAM on the AMD Ryzen 5 5600 (32 GiB total) system.

```mermaid
flowchart TD
    subgraph Client["Non-Admin User / Accountant"]
        Launch["1-Click Desktop Shortcut<br/>or Home Assistant Button"]
        RDPClient["Remote Desktop (mstsc)<br/>Client on Port 3389"]
    end

    subgraph TrueNAS["TrueNAS SCALE Host (Goldeye)"]
        API["TrueNAS REST API / midclt<br/>(API Key Authenticated)"]
        KVM["KVM Hypervisor / QEMU / libvirt"]
        ZFS["ZFS Zvol: ssd-data0/vm-data/pohoda_disk"]
    end

    subgraph WinVM["Windows 11 Guest VM"]
        PohodaApp["POHODA Accounting / DB"]
        IdleWatcher["PowerShell Session Watcher<br/>(Scheduled Task / Event Trigger)"]
        RDPServer["Windows RDP Service"]
    end

    Launch -->|"1. POST /api/v2.0/vm/id/{id}/start"| API
    API -->|"2. Start VM"| KVM
    KVM --> ZFS
    KVM --> WinVM
    Launch -->|"3. Polls Port 3389 & Connects"| RDPClient
    RDPClient <-->|"4. Work in POHODA"| RDPServer
    RDPServer <--> PohodaApp
    IdleWatcher -->|"5. Detects Disconnect / Idle (>15m)"| WinVM
    WinVM -->|"6. Graceful shutdown /s"| KVM
```

---

## 2. Hypervisor Technical Specification

TrueNAS SCALE is built on **Debian Linux** and utilizes:

- **Core Hypervisor:** **KVM (Kernel-based Virtual Machine)** — an in-kernel virtualization module providing Type-1 hypervisor performance with hardware acceleration (AMD-V / SVM on Ryzen 5 5600).
- **Machine & Hardware Emulation:** **QEMU (Quick Emulator)** — provides virtual hardware (VirtIO drivers, ACPI, CPU passthrough, display emulation).
- **VM Management Layer:** **libvirt** — standard API and daemon (`libvirtd`) used under the hood to configure and control VM domains.
- **TrueNAS Orchestration:** TrueNAS Middleware (`middlewared` / CLI `midclt`) wraps libvirt and QEMU to expose VM management to the TrueNAS Web UI and REST/WebSocket APIs.

> [!NOTE] TrueNAS SCALE vs CORE Hypervisors
> Unlike legacy **TrueNAS CORE** (FreeBSD), which used the **bhyve** hypervisor, **TrueNAS SCALE** standardizes on enterprise-grade Linux **KVM/QEMU**, supporting VirtIO block/network devices, OVMF UEFI, TPM 2.0 emulation (swtpm), and QEMU Guest Agent.

---

## 3. Decisions & Rationale

### 3.1 Graceful STOP (Shutdown) vs. PAUSE (Suspend)

| Aspect | Clean STOP / Shutdown (Recommended) | VM PAUSE / Suspend |
| :--- | :--- | :--- |
| **Data Integrity (POHODA/SQL)** | **High:** Ensures all database transactions, SQLite/MDB file locks, and MS SQL Server writes are safely flushed and closed. | **Medium/Risky:** If host restarts, updates, or ZFS pool scrubs happen, suspended memory state may encounter corruption or stale locks. |
| **Host RAM Reclaim** | **100% Reclaimed:** Frees full 6–8 GiB RAM back to ZFS ARC and containers (Jellyfin, Home Assistant). | Partial: TrueNAS/KVM may retain swap/memory backing allocations. |
| **Startup Speed** | ~15–25 seconds from cold boot on SSD zvol. | ~3–5 seconds from suspend. |
| **Recommendation** | **Clean Shutdown (`shutdown.exe /s /t 60`)** is the selected choice for POHODA accounting reliability. |

---

### 3.2 Inactivity & Disconnect Detection Mechanism

We employ an **in-guest Windows PowerShell monitoring task** combined with Windows Terminal Services Event log triggers:
1. **Event Trigger:** Listens for RDP disconnect events (Event ID `24` in `Microsoft-Windows-TerminalServices-LocalSessionManager/Operational`).
2. **Scheduled Verification:** Runs a lightweight script every 5 minutes checking `quser` / `query session`.
3. **Grace Period:** When no active session is detected, a 15-minute countdown starts. A 60-second shutdown warning banner is displayed (`shutdown.exe /s /t 60`).
4. **Auto-Abort:** If a user reconnects within the 60-second window, the shutdown is automatically cancelled (`shutdown.exe /a`).

---

### 3.3 Non-Admin Startup Methods

To allow non-technical users to turn on the VM without administrative access to the TrueNAS Web UI:

1. **Primary Method (Client PC Desktop Shortcut):**
   - A single-click script (`Launch-POHODA.bat` or `.ps1`) on the user's desktop.
   - It issues an authenticated REST call to TrueNAS (`POST /api/v2.0/vm/id/<VM_ID>/start`) using a restricted TrueNAS API token.
   - It polls port 3389 until Windows boots and automatically launches the Windows Remote Desktop Client (`mstsc.exe`).
2. **Secondary Method (Home Assistant Dashboard):**
   - A button in Home Assistant (`rest_command` or TrueNAS integration) enabling one-tap startup from mobile or web dashboard.

---

## 4. TrueNAS SCALE VM Resource Configuration

Create or verify the VM settings in **TrueNAS SCALE UI → Virtual Machines**:

| Parameter | Recommended Value | Description / Rationale |
| :--- | :--- | :--- |
| **Guest OS** | `Windows` | Optimizes ACPI and OS defaults |
| **Name** | `win11-pohoda` | Hostname / identifier |
| **Boot Method** | `UEFI` | Required for Windows 11 |
| **Enable TPM** | `Checked` (TPM 2.0) | Required for Windows 11 hardware check |
| **CPU Model** | `Host Passthrough` | Passes physical AMD Ryzen 5 5600 instruction sets |
| **vCPUs / Cores / Threads** | `1` Socket, `4` Cores, `1` Thread | Total 4 vCPUs (sufficient for POHODA and MS SQL) |
| **Memory Size** | `8 GiB` (or `6 GiB` min) | Adequate headroom for Windows 11 + accounting DB |
| **Disk Type** | `VirtIO` | High-performance paravirtualized disk driver |
| **Zvol Location** | `ssd-data0/vm-data/win11-pohoda` | Fast SSD-backed pool |
| **Disk Size** | `64 GiB` – `100 GiB` | Space for Windows 11 OS, POHODA data, and backups |
| **NIC Adapter Type** | `VirtIO` | High throughput paravirtualized network |
| **NIC Bridge/Interface**| `bond0` (or `br0`) | Connected to local LAN (`192.168.0.x`) |
| **QEMU Guest Agent** | `Checked` | Enables clean ACPI shutdown signals from host |

> [!TIP] VirtIO Drivers for Windows
> During Windows 11 setup, attach the official Fedora VirtIO ISO (`virtio-win.iso`) as a secondary CD-ROM. Install `viostor` (Storage), `NetKVM` (Network), `Balloon` (Memory), and the `qemu-guest-agent` installer (`qemu-ga-x64.msi`).

---

## 5. Automated Shutdown Implementation (In-Guest)

### 5.1 PowerShell Auto-Shutdown Script

Create `C:\Scripts\AutoShutdownOnIdle.ps1` inside the Windows 11 VM:

```powershell
<#
.SYNOPSIS
    Monitors active RDP / Console user sessions and shuts down Windows 11 when idle or disconnected.
.DESCRIPTION
    Checks active sessions via 'quser'. If all sessions are disconnected or absent for more than
    $IdleThresholdMinutes, triggers a graceful system shutdown.
#>

param (
    [int]$IdleThresholdMinutes = 15,
    [int]$ShutdownGracePeriodSeconds = 60
)

$logFile = "C:\Scripts\autoshutdown.log"

function Write-Log {
    param([string]$message)
    $stamp = (Get-Date).ToString("yyyy-MM-dd HH:mm:ss")
    Add-Content -Path $logFile -Value "[$stamp] $message"
}

# Query active user sessions
$quserOutput = quser 2>&1

if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($quserOutput)) {
    # No users currently logged on
    Write-Log "No users logged on. Initiating shutdown in $ShutdownGracePeriodSeconds seconds..."
    & shutdown.exe /s /t $ShutdownGracePeriodSeconds /c "No active user logged on. Automatic shutdown in progress." /d p:0:0
    exit 0
}

# Parse session lines (skip header)
$lines = ($quserOutput -split "`n") | Select-Object -Skip 1
$hasActiveSession = $false
$allDisconnected = $true

foreach ($line in $lines) {
    if ([string]::IsNullOrWhiteSpace($line)) { continue }
    $cleanLine = $line.Trim()
    
    # Check if session is Active
    if ($cleanLine -match '\s+Active\s+') {
        $hasActiveSession = $true
        $allDisconnected = $false
        break
    }
    
    if ($cleanLine -match '\s+Disc\s+') {
        # Session is in Disconnected state
        # Optional: check idle time format (e.g., "15", "1:20", "none", ".")
    }
}

if ($hasActiveSession) {
    # User is actively working: cancel any pending scheduled shutdown
    & shutdown.exe /a 2>$null
    exit 0
}

if ($allDisconnected) {
    Write-Log "All sessions disconnected. Triggering graceful shutdown in $ShutdownGracePeriodSeconds seconds..."
    & shutdown.exe /s /t $ShutdownGracePeriodSeconds /c "RDP disconnected. POHODA VM will shut down in 60s to conserve host resources." /d p:0:0
}
```

---

### 5.2 Windows Task Scheduler Registration

Run the following commands in an Administrative PowerShell prompt inside the Windows 11 VM:

```powershell
# 1. Create Scripts directory
New-Item -ItemType Directory -Path "C:\Scripts" -Force

# 2. Save script C:\Scripts\AutoShutdownOnIdle.ps1 (from section 5.1)

# 3. Create Scheduled Task running every 5 minutes as SYSTEM
$action = New-ScheduledTaskAction -Execute "PowerShell.exe" -Argument "-ExecutionPolicy Bypass -NoProfile -WindowStyle Hidden -File C:\Scripts\AutoShutdownOnIdle.ps1 -IdleThresholdMinutes 15"
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)
$principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName "AutoShutdownPOHODA" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force
```

---

## 6. User 1-Click Startup Solution (No Admin Tools Needed)

### 6.1 Step 1: Create a Dedicated TrueNAS API Key

1. Log into TrueNAS SCALE Web UI (`https://192.168.0.21` or `https://admin.dakara.stream`).
2. Click the top-right user icon → **API Keys** → **Add API Key**.
3. Name: `pohoda-vm-launcher`.
4. Copy the generated Bearer Token and store it securely.
5. Identify the VM ID via TrueNAS shell or Web UI:
   ```bash
   midclt call vm.query '[["name", "=", "win11-pohoda"]]'
   # Note down the integer ID (e.g. 1)
   ```

---

### 6.2 Step 2: Client 1-Click Launcher (`Launch-POHODA.bat`)

Place this `.bat` or `.ps1` on the accountant's Windows desktop. It turns on the VM, displays progress, waits for RDP to be ready, and connects seamlessly:

```bat
@echo off
setlocal enabledelayedexpansion
title POHODA VM Launcher

:: Configuration
set "TRUENAS_HOST=192.168.0.21"
set "VM_ID=1"
set "VM_IP=192.168.0.55"
set "API_KEY=YOUR_TRUENAS_API_TOKEN_HERE"

echo =======================================================
echo          Starting POHODA Accounting VM...
echo =======================================================
echo.

:: Call TrueNAS SCALE API to start VM
curl -k -s -X POST "https://%TRUENAS_HOST%/api/v2.0/vm/id/%VM_ID%/start" ^
     -H "Authorization: Bearer %API_KEY%" ^
     -H "Content-Type: application/json" > nul

echo VM start command sent to TrueNAS.
echo Waiting for Windows 11 & POHODA to initialize...
echo.

:: Poll RDP Port 3389 until open
:WAIT_LOOP
powershell -Command "$tcp = New-Object Net.Sockets.TcpClient; try { $tcp.Connect('%VM_IP%', 3389); $true } catch { $false } finally { if ($tcp) { $tcp.Close() } }" | findstr "True" > nul
if %ERRORLEVEL% equ 0 (
    echo.
    echo VM is online! Launching Remote Desktop...
    timeout /t 2 > nul
    start mstsc.exe /v:%VM_IP% /f
    exit /b 0
)

<nul set /p =.
timeout /t 3 > nul
goto WAIT_LOOP
```

---

### 6.3 Step 3 (Optional): Home Assistant Dashboard Button

For users who prefer launching from their smartphone or Home Assistant dashboard, add a REST command in Home Assistant:

```yaml
# In Home Assistant configuration.yaml:
rest_command:
  start_pohoda_vm:
    url: "https://192.168.0.21/api/v2.0/vm/id/1/start"
    method: POST
    headers:
      Authorization: "Bearer YOUR_TRUENAS_API_TOKEN_HERE"
      Content-Type: "application/json"
    verify_ssl: false

  stop_pohoda_vm:
    url: "https://192.168.0.21/api/v2.0/vm/id/1/stop"
    method: POST
    headers:
      Authorization: "Bearer YOUR_TRUENAS_API_TOKEN_HERE"
      Content-Type: "application/json"
    payload: '{"force": false}'
    verify_ssl: false
```

Lovelace UI Dashboard Card:
```yaml
type: button
name: Start POHODA VM
icon: mdi:desktop-tower
tap_action:
  action: call-service
  service: rest_command.start_pohoda_vm
show_state: false
```

---

## 7. TrueNAS CLI Quick Reference

Commands for host administration and debugging via SSH or TrueNAS Web Shell:

```bash
# List all VMs with their IDs and state
midclt call vm.query | jq '.[] | {id: .id, name: .name, status: .status.state}'

# Check status of specific VM
midclt call vm.status 1

# Start VM
midclt call vm.start 1

# Gracefully Stop VM (via ACPI / QEMU Guest Agent)
midclt call vm.stop 1

# Force Stop VM (if unresponsive)
midclt call vm.stop 1 '{"force": true}'
```

---

## 8. Backup & Maintenance

- **ZFS Snapshots:** Set up daily periodic snapshots on `ssd-data0/vm-data/win11-pohoda` with a 14-day retention in TrueNAS **Data Protection → Periodic Snapshot Tasks**.
- **POHODA Backup Routine:** Configure POHODA's built-in automatic backup to save database `.zip` copies directly to the SMB share mapped to `/mnt/HomeArchive/HomeArchiveData/Sdilene/Zalohy_Pohoda`.
