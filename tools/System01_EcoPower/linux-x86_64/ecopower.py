#!/usr/bin/env python3
"""EcoPower: GTX 1080 启用/禁用 + 机械硬盘休眠/唤醒 (Linux / Windows)。

只用标准库。状态写入 state.json，开机由 systemd / 计划任务执行 `apply` 恢复。
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import time

WIN = os.name == "nt"
if WIN:
    STATE_DIR = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "ecopower")
    INSTALL_DIR = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "ecopower")
else:
    STATE_DIR = "/var/lib/ecopower"
    INSTALL_DIR = "/usr/local/lib/ecopower"
STATE_FILE = os.path.join(STATE_DIR, "state.json")
UDEV_RULE = "/etc/udev/rules.d/99-ecopower.rules"
UNIT = "/etc/systemd/system/ecopower.service"
MODPROBE = "/etc/modprobe.d/ecopower-gpu.conf"
TASK = "EcoPowerApply"


class Fail(Exception):
    pass


def run(*cmd, check=True):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=subprocess.CREATE_NO_WINDOW if WIN else 0)
    if check and p.returncode != 0:
        raise Fail(f"Command failed ({p.returncode}): {' '.join(cmd)}\n{(p.stderr or p.stdout).strip()}")
    return p


def read(path, default=""):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return default


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"gpu": None, "sleeping": []}


def save_state(state):
    os.makedirs(STATE_DIR, exist_ok=True)
    write(STATE_FILE + ".tmp", json.dumps(state, indent=2))
    os.chmod(STATE_FILE + ".tmp", 0o644)  # 图形界面以普通用户读取
    os.replace(STATE_FILE + ".tmp", STATE_FILE)


def is_admin():
    if WIN:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    return os.geteuid() == 0


# ───────────────────────────── Linux ─────────────────────────────

def nvidia_functions():
    """1080 的所有 PCI 功能 (显卡 + HDMI 声卡)。"""
    return [d for d in sorted(glob.glob("/sys/bus/pci/devices/*"))
            if read(d + "/vendor") == "0x10de"]


def motherboard_display_connected():
    for card in glob.glob("/sys/class/drm/card[0-9]*"):
        if "-" in os.path.basename(card):
            continue
        if read(card + "/device/vendor") in ("0x8086", "0x1002"):
            if any(read(c + "/status") == "connected" for c in glob.glob(card + "-*")):
                return True
    return False


def linux_gpu_status():
    funcs = nvidia_functions()
    if not funcs:
        return "No NVIDIA GPU found"
    d = funcs[0]
    driver = os.path.basename(os.path.realpath(d + "/driver")) if os.path.exists(d + "/driver") else "none"
    text = f"driver={driver}  power state={read(d + '/power_state', '?')}"
    if driver == "nvidia" and shutil.which("nvidia-smi"):
        p = run("nvidia-smi", "--query-gpu=power.draw,pstate", "--format=csv,noheader", check=False)
        if p.returncode == 0:
            text += f"  draw={p.stdout.strip()}"
    return text


def rebuild_initramfs():
    if shutil.which("update-initramfs"):
        run("update-initramfs", "-u")
    elif shutil.which("dracut"):
        run("dracut", "-f")


def linux_gpu(state, on):
    prime = shutil.which("prime-select")
    current = run(prime, "query", check=False).stdout.strip() if prime else ""
    if on and current != "intel" and not os.path.exists(MODPROBE):
        print("The GPU is already enabled; nothing to change.")
        return
    print("Updating driver settings and rebuilding initramfs (a minute or two)...")
    if on:
        if os.path.exists(MODPROBE):
            os.remove(MODPROBE)
            rebuild_initramfs()
        if prime:
            run(prime, state.pop("prime_before", None) or "on-demand")
    else:
        if prime:
            if current in ("nvidia", "on-demand"):
                state["prime_before"] = current
            run(prime, "intel")
        else:
            write(MODPROBE, "".join(
                f"blacklist {m}\ninstall {m} /bin/false\n"
                for m in ("nouveau", "nvidia", "nvidia_drm", "nvidia_modeset", "nvidia_uvm")))
            rebuild_initramfs()
    print("Done. Takes effect after a restart.")


def linux_gpu_lowpower():
    """开机后让内核自动挂起无人使用的独显。
    不直接写显卡寄存器: 安全启动的内核锁定会拒绝 (Operation not permitted)。"""
    for d in nvidia_functions():
        write(d + "/power/control", "auto")


def linux_disks():
    out = run("lsblk", "-J", "-o", "NAME,PATH,TYPE,SERIAL,MODEL,SIZE,ROTA,TRAN,FSTYPE,MOUNTPOINTS").stdout
    disks = []
    for d in json.loads(out)["blockdevices"]:
        if d["type"] != "disk" or not d["rota"] or not d.get("serial"):
            continue
        parts = d.get("children") or [d]
        mounts = [m for p in parts for m in (p.get("mountpoints") or []) if m]
        if any(m in ("/", "/boot", "/boot/efi", "/home", "[SWAP]") for m in mounts):
            continue
        disks.append({"id": d["serial"], "dev": d["path"], "model": (d["model"] or "").strip(),
                      "size": d["size"], "tran": d["tran"], "parts": parts, "mounts": mounts})
    return disks


def scsi_start_stop(dev, start):
    """SCSI START STOP UNIT，对 USB 硬盘盒和 SATA 盘都适用，且可以再唤醒 (不会下电 USB 口)。"""
    import ctypes
    import fcntl

    class SgIoHdr(ctypes.Structure):
        _fields_ = [("interface_id", ctypes.c_int), ("dxfer_direction", ctypes.c_int),
                    ("cmd_len", ctypes.c_ubyte), ("mx_sb_len", ctypes.c_ubyte),
                    ("iovec_count", ctypes.c_ushort), ("dxfer_len", ctypes.c_uint),
                    ("dxferp", ctypes.c_void_p), ("cmdp", ctypes.c_void_p), ("sbp", ctypes.c_void_p),
                    ("timeout", ctypes.c_uint), ("flags", ctypes.c_uint), ("pack_id", ctypes.c_int),
                    ("usr_ptr", ctypes.c_void_p), ("status", ctypes.c_ubyte),
                    ("masked_status", ctypes.c_ubyte), ("msg_status", ctypes.c_ubyte),
                    ("sb_len_wr", ctypes.c_ubyte), ("host_status", ctypes.c_ushort),
                    ("driver_status", ctypes.c_ushort), ("resid", ctypes.c_int),
                    ("duration", ctypes.c_uint), ("info", ctypes.c_uint)]

    cdb = (ctypes.c_ubyte * 6)(0x1B, 0, 0, 0, 1 if start else 0, 0)
    sense = (ctypes.c_ubyte * 32)()
    hdr = SgIoHdr(interface_id=ord("S"), dxfer_direction=-1, cmd_len=6, mx_sb_len=32,
                  cmdp=ctypes.addressof(cdb), sbp=ctypes.addressof(sense), timeout=30000)
    fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
    try:
        fcntl.ioctl(fd, 0x2285, hdr)  # SG_IO
    finally:
        os.close(fd)
    if hdr.status or hdr.host_status or (hdr.driver_status & 0x0F):
        raise Fail(f"{dev} rejected the {'wake' if start else 'sleep'} command (the USB enclosure may not support it)")


def linux_udev(sleeping, disk):
    """让桌面不自动挂载休眠中的盘，否则一登录就被唤醒。"""
    if sleeping:
        write(UDEV_RULE, "".join(
            f'ENV{{ID_SERIAL_SHORT}}=="{s}", ENV{{UDISKS_IGNORE}}="1"\n' for s in sleeping))
    elif os.path.exists(UDEV_RULE):
        os.remove(UDEV_RULE)
    run("udevadm", "control", "--reload")
    # 只触发这一块盘: 全量触发会读到并唤醒其它休眠中的盘
    run("udevadm", "trigger", "--action=change", *sorted({disk["dev"], *(p["path"] for p in disk["parts"])}))
    run("udevadm", "settle", check=False)


def linux_disk_sleep(disk):
    os.sync()
    for m in sorted(disk["mounts"], key=len, reverse=True):
        p = run("umount", m, check=False)
        if p.returncode != 0:
            raise Fail(f"{m} is in use, so the disk was not put to sleep. Close programs using it and retry.\n{p.stderr.strip()}")


def linux_disk_mount(disk):
    user = os.environ.get("SUDO_USER")
    if os.environ.get("PKEXEC_UID"):  # 从图形界面启动
        import pwd
        user = pwd.getpwuid(int(os.environ["PKEXEC_UID"])).pw_name
    for p in disk["parts"]:
        if not p.get("fstype") or any(p.get("mountpoints") or []):
            continue
        cmd = ["udisksctl", "mount", "-b", p["path"]]
        if user and user != "root":
            cmd = ["runuser", "-u", user, "--"] + cmd
        r = run(*cmd, check=False)
        print(r.stdout.strip() or f"{p['path']} is awake but could not be mounted; open it in the file manager: {r.stderr.strip()}")


def linux_disk_power(dev):
    if not shutil.which("hdparm") or not is_admin():
        return ""
    out = run("hdparm", "-C", dev, check=False).stdout  # 查询不会唤醒硬盘
    if "standby" in out or "sleeping" in out:
        return "spun down"
    return "spinning" if "active" in out else ""


def linux_install():
    os.makedirs(INSTALL_DIR, exist_ok=True)
    target = os.path.join(INSTALL_DIR, "ecopower.py")
    if os.path.abspath(__file__) != target:
        shutil.copyfile(__file__, target)  # 开机以 root 运行的副本，普通用户不可改
        os.chmod(target, 0o644)
    write(UNIT, f"""[Unit]
Description=EcoPower restore last power settings
After=local-fs.target suspend.target hibernate.target

[Service]
Type=oneshot
ExecStart={sys.executable} -I {target} apply

[Install]
WantedBy=multi-user.target suspend.target hibernate.target
""")
    run("systemctl", "daemon-reload")
    run("systemctl", "enable", "ecopower.service")


def linux_uninstall():
    run("systemctl", "disable", "ecopower.service", check=False)
    if os.path.exists(UNIT):
        os.remove(UNIT)
    run("systemctl", "daemon-reload")


# ──────────────────────────── Windows ────────────────────────────

def ps(script):
    pre = "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    return run("powershell", "-NoProfile", "-NonInteractive", "-Command", pre + script).stdout.strip()


def ps_json(script):
    out = ps(f"ConvertTo-Json -Compress -InputObject @({script})")
    return json.loads(out) if out else []


def win_gpus():
    return ps_json("Get-PnpDevice -Class Display -PresentOnly | "
                   "Where-Object InstanceId -like 'PCI\\VEN_10DE*' | "
                   "Select-Object InstanceId,FriendlyName,Status,@{n='Problem';e={[string]$_.Problem}}")


def win_gpu_status():
    gpus = win_gpus()
    if not gpus:
        return "No NVIDIA GPU found"
    return "; ".join(f"{g['FriendlyName']}: {'disabled' if 'DISABLED' in g['Problem'] else g['Status']}" for g in gpus)


def win_motherboard_display():
    return bool(ps_json("Get-CimInstance Win32_VideoController | Where-Object { "
                        "$_.PNPDeviceID -match 'VEN_(8086|1002)' -and $_.CurrentHorizontalResolution } | "
                        "Select-Object Name"))


def win_gpu(on):
    for g in win_gpus():
        verb = "/enable-device" if on else "/disable-device"
        p = run("pnputil", verb, g["InstanceId"], check=False)
        if p.returncode not in (0, 3010):
            raise Fail(f"pnputil failed: {p.stdout.strip()}")
        print(f"{g['FriendlyName']} {'enabled' if on else 'disabled'}" + (", restart required" if p.returncode == 3010 else ""))


def win_disks():
    rows = ps_json(
        "$m=@{}; Get-PhysicalDisk | ForEach-Object { $m[[string]$_.DeviceId]=[string]$_.MediaType };"
        "Get-Disk | Where-Object { -not $_.IsBoot -and -not $_.IsSystem -and $m[[string]$_.Number] -ne 'SSD' } | "
        "ForEach-Object { [pscustomobject]@{ id=([string]$_.SerialNumber).Trim(); num=$_.Number; "
        "model=$_.FriendlyName; bytes=$_.Size; tran=[string]$_.BusType; offline=$_.IsOffline; "
        "letters=@(Get-Partition -DiskNumber $_.Number -ErrorAction SilentlyContinue | "
        "Where-Object DriveLetter | ForEach-Object { [string]$_.DriveLetter }) } }")
    for d in rows:
        d["size"] = f"{d['bytes'] / 1e12:.1f}TB"
        d["mounts"] = [x + ":" for x in d["letters"] if x.strip("\x00")]
        d["dev"] = rf"\\.\PhysicalDrive{d['num']}"
    return [d for d in rows if d["id"]]


def win_handle(path):
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    h = k.CreateFileW(path, 0xC0000000, 3, None, 3, 0, None)
    if h == wintypes.HANDLE(-1).value:
        raise Fail(f"Cannot open {path} (error {ctypes.get_last_error()})")
    return k, wintypes.HANDLE(h)


def win_ioctl(k, h, code, buf=None):
    import ctypes
    from ctypes import wintypes
    n = wintypes.DWORD()
    size = ctypes.sizeof(buf) if buf is not None else 0
    ptr = ctypes.byref(buf) if buf is not None else None
    return k.DeviceIoControl(h, code, ptr, size, ptr, size, ctypes.byref(n), None)


def win_scsi_start_stop(dev, start):
    import ctypes
    from ctypes import wintypes

    class Sptd(ctypes.Structure):
        _fields_ = [("Length", wintypes.USHORT), ("ScsiStatus", ctypes.c_ubyte), ("PathId", ctypes.c_ubyte),
                    ("TargetId", ctypes.c_ubyte), ("Lun", ctypes.c_ubyte), ("CdbLength", ctypes.c_ubyte),
                    ("SenseInfoLength", ctypes.c_ubyte), ("DataIn", ctypes.c_ubyte),
                    ("DataTransferLength", wintypes.ULONG), ("TimeOutValue", wintypes.ULONG),
                    ("DataBuffer", ctypes.c_void_p), ("SenseInfoOffset", wintypes.ULONG),
                    ("Cdb", ctypes.c_ubyte * 16)]

    s = Sptd(Length=ctypes.sizeof(Sptd), CdbLength=6, DataIn=2, TimeOutValue=30)
    s.Cdb[0], s.Cdb[4] = 0x1B, 1 if start else 0
    k, h = win_handle(dev)
    try:
        if not win_ioctl(k, h, 0x4D014, s) or s.ScsiStatus:  # IOCTL_SCSI_PASS_THROUGH_DIRECT
            raise Fail(f"{dev} rejected the {'wake' if start else 'sleep'} command (the USB enclosure may not support it)")
    finally:
        k.CloseHandle(h)


def win_disk_sleep(disk):
    """先锁住每个卷 (有打开的文件就会失败)，卸载后再脱机，避免强拔。"""
    held = []
    try:
        for m in disk["mounts"]:
            ps(f"Write-VolumeCache -DriveLetter {m[0]}")
            k, h = win_handle("\\\\.\\" + m)
            held.append((k, h))
            if not win_ioctl(k, h, 0x00090018):  # FSCTL_LOCK_VOLUME
                raise Fail(f"{m} is in use, so the disk was not put to sleep. Close programs using it and retry.")
            win_ioctl(k, h, 0x00090020)  # FSCTL_DISMOUNT_VOLUME
        ps(f"Set-Disk -Number {disk['num']} -IsOffline $true")
    finally:
        for k, h in held:
            k.CloseHandle(h)


def win_install():
    if "WindowsApps" in sys.executable:
        raise Fail("Microsoft Store Python cannot run at boot. Install Python from python.org (check Install for all users).")
    os.makedirs(INSTALL_DIR, exist_ok=True)
    target = os.path.join(INSTALL_DIR, "ecopower.py")
    if os.path.normcase(os.path.abspath(__file__)) != os.path.normcase(target):
        shutil.copyfile(__file__, target)
    run("schtasks", "/Create", "/F", "/TN", TASK, "/SC", "ONSTART", "/RU", "SYSTEM", "/RL", "HIGHEST",
        "/TR", f'"{sys.executable}" -I "{target}" apply')


# ───────────────────────────── 通用 ──────────────────────────────

def disks():
    return win_disks() if WIN else linux_disks()


def install():
    win_install() if WIN else linux_install()


def set_gpu(on, force=False):
    state = load_state()
    if not on and not force:
        ok = win_motherboard_display() if WIN else motherboard_display_connected()
        if not ok:
            raise Fail("No monitor detected on the motherboard output, so disabling the GPU would black out the screen. Cancelled.\n"
                       "Connect the monitor to the motherboard first (enable the iGPU in BIOS), or add --force.")
    install()
    if WIN:
        win_gpu(on)
    else:
        linux_gpu(state, on)
    state["gpu"] = "on" if on else "off"
    save_state(state)


def set_disk(disk, sleep):
    state = load_state()
    install()
    sleeping = [s for s in state["sleeping"] if s != disk["id"]]
    if sleep:
        if WIN:
            if not disk["offline"]:
                win_disk_sleep(disk)
        else:
            linux_disk_sleep(disk)
            linux_udev(sleeping + [disk["id"]], disk)
        state["sleeping"] = sleeping + [disk["id"]]
        save_state(state)  # 先记录: 即使停转指令失败，这块盘也保持脱离系统
        (win_scsi_start_stop if WIN else scsi_start_stop)(disk["dev"], False)
        print(f"{disk['model']} is asleep")
    else:
        state["sleeping"] = sleeping
        save_state(state)
        if not WIN:
            linux_udev(sleeping, disk)
        (win_scsi_start_stop if WIN else scsi_start_stop)(disk["dev"], True)
        if WIN:
            ps(f"Set-Disk -Number {disk['num']} -IsOffline $false")
        else:
            linux_disk_mount(disk)
        print(f"{disk['model']} is awake")


def apply():
    """开机 / 睡眠唤醒后执行: 把硬件恢复成上次选择的状态。"""
    state = load_state()
    if not WIN and state["gpu"] == "off":
        linux_gpu_lowpower()
    wanted = set(state["sleeping"])
    for _ in range(15):  # USB 硬盘枚举较慢
        found = {d["id"]: d for d in disks()} if wanted else {}
        if wanted <= found.keys():
            break
        time.sleep(2)
    errors = []
    for serial in wanted:
        d = found.get(serial)
        if not d:
            continue
        try:
            if WIN:
                if not d["offline"]:
                    win_disk_sleep(d)
                win_scsi_start_stop(d["dev"], False)
            else:
                linux_disk_sleep(d)
                scsi_start_stop(d["dev"], False)
        except (Fail, OSError) as e:
            errors.append(str(e))
    if errors:
        raise Fail("\n".join(errors))


def status():
    state = load_state()
    saved = {"on": "enabled", "off": "disabled", None: "not set"}[state["gpu"]]
    print(f"\nGPU  saved setting={saved}\n      {win_gpu_status() if WIN else linux_gpu_status()}")
    print("\nHard disks")
    found = disks()
    for i, d in enumerate(found, 1):
        mark = "sleep" if d["id"] in state["sleeping"] else "awake"
        power = "" if WIN else linux_disk_power(d["dev"])
        print(f"  [{i}] {d['model']}  {d['size']}  {d['tran']}  setting={mark}  "
              f"{power}  {' '.join(d['mounts'])}".rstrip())
    if not found:
        print("  (none found)")
    return found


def measure(seconds=10):
    """实测 CPU 封装功耗 (Intel RAPL，需要 root)。读不到时返回 None。"""
    base = "/sys/class/powercap/intel-rapl:0/"
    first = None if WIN else read(base + "energy_uj")
    if not first:
        return {"cpu_w": None}
    start = time.monotonic()
    time.sleep(seconds)
    used = int(read(base + "energy_uj")) - int(first)
    if used < 0:  # 计数器回绕
        used += int(read(base + "max_energy_range_uj"))
    return {"cpu_w": round(used / 1e6 / (time.monotonic() - start), 1)}


def pick(arg, found):
    if arg == "all":
        return found
    by_id = [d for d in found if d["id"] == arg]
    if by_id:
        return by_id
    if arg.isdigit() and 1 <= int(arg) <= len(found):
        return [found[int(arg) - 1]]
    raise Fail(f"No disk numbered {arg}")


def eco(sleep, force=False):
    """一键节能 / 一键恢复。硬盘先做 (立即生效)，显卡后做 (需重启)。"""
    errors = []
    for d in disks():
        try:
            set_disk(d, sleep)
        except (Fail, OSError) as e:
            errors.append(str(e))
    try:
        set_gpu(not sleep, force)
    except (Fail, OSError) as e:
        errors.append(str(e))
    if errors:
        raise Fail("\n".join(errors))


def uninstall():
    """撤销一切: 唤醒硬盘、启用显卡、删除开机项。"""
    eco(False)
    if WIN:
        run("schtasks", "/Delete", "/F", "/TN", TASK, check=False)
    else:
        linux_uninstall()
    shutil.rmtree(INSTALL_DIR, ignore_errors=True)
    shutil.rmtree(STATE_DIR, ignore_errors=True)
    print("Uninstalled.")


USAGE = """Usage: ecopower [status | eco | restore | gpu on|off | disk sleep|wake <number|all> | measure | uninstall]
For the window, run run_linux.sh / run_win.bat. --force: disable the GPU even with no motherboard monitor."""


def command(args):
    force = "--force" in args
    args = [a for a in args if a != "--force"]
    if args == ["status"]:
        status()
        return
    if args and args[0] in ("-h", "--help", "help"):
        print(USAGE)
        return
    if not is_admin():
        raise Fail("Administrator rights needed. Start with run_linux.sh / run_win.bat.")
    if args == ["apply"]:
        apply()
    elif args == ["measure"]:
        print(json.dumps(measure()))
    elif args in (["eco"], ["restore"]):
        eco(args[0] == "eco", force)
    elif args in (["gpu", "on"], ["gpu", "off"]):
        set_gpu(args[1] == "on", force)
    elif len(args) == 3 and args[0] == "disk" and args[1] in ("sleep", "wake"):
        for d in pick(args[2], disks()):
            set_disk(d, args[1] == "sleep")
    elif args == ["uninstall"]:
        uninstall()
    else:
        raise Fail(USAGE)


def main():
    try:
        command(sys.argv[1:] or ["help"])
    except (Fail, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
