#!/usr/bin/env python3
"""EcoPower 图形界面 (PyQt5)。界面以普通用户运行，修改和实测交给 ecopower.py (Linux 经 pkexec 提权)。"""
import json
import os
import subprocess
import sys
import threading
import time

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QApplication, QInputDialog, QMessageBox, QWidget

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # -I 模式下脚本目录不在 sys.path
sys.dont_write_bytecode = True
import ecopower as core

W, H = 1000, 700
TEXT, MUTED, DIM = "#eef2f8", "#93a0b8", "#5d6b85"
GREEN, AMBER, BLUE, VIOLET, RED = "#34d399", "#fbbf24", "#60a5fa", "#a78bfa", "#f87171"
FONT = "Microsoft YaHei UI" if core.WIN else "Noto Sans CJK SC"
LOG = os.path.join(os.environ.get("APPDATA") if core.WIN else os.path.expanduser("~/.config"),
                   "ecopower", "power_log.json")

# 读不到的部件按常见典型值估算 (瓦)，界面上一律标注"估算"
DISK_IDLE_W, DISK_STANDBY_W = 1.5, 0.2
BASE_W = 18          # 主板、内存、固态硬盘、机箱风扇
WIN_CPU_W = 10       # Windows 下没有 RAPL 读数
PSU_EFFICIENCY = 0.85


# ───────────────────────────── 数据 ──────────────────────────────

def snapshot():
    """读取当前状态 (不需要 root，也不会唤醒硬盘)。"""
    state = core.load_state()
    s = {"saved": state["gpu"], "sleeping": set(state["sleeping"]), "disks": core.disks(),
         "name": "", "watts": None, "temp": None, "fan": None, "pstate": "", "driver": False}
    if core.WIN:
        gpus = core.win_gpus()
        off = bool(gpus) and all("DISABLED" in g["Problem"] for g in gpus)
        s.update(present=bool(gpus), name=gpus[0]["FriendlyName"] if gpus else "",
                 off=off, pending=False, driver=not off, mb=core.win_motherboard_display())
    else:
        funcs = core.nvidia_functions()
        driver = bool(funcs) and os.path.basename(os.path.realpath(funcs[0] + "/driver")) == "nvidia"
        prime = core.shutil.which("prime-select")
        off = (core.run(prime, "query", check=False).stdout.strip() == "intel" if prime
               else os.path.exists(core.MODPROBE))
        s.update(present=bool(funcs), off=off, pending=off == driver, driver=driver,
                 mb=core.motherboard_display_connected(),
                 pstate=core.read(funcs[0] + "/power_state") if funcs else "")
    if s["driver"] and core.shutil.which("nvidia-smi"):
        p = core.run("nvidia-smi", "--query-gpu=name,pstate,power.draw,fan.speed,temperature.gpu",
                     "--format=csv,noheader,nounits", check=False)
        if p.returncode == 0:
            name, pstate, watts, fan, temp = p.stdout.strip().splitlines()[0].split(", ")
            number = lambda v: float(v) if v.replace(".", "", 1).isdigit() else None
            s.update(name=name, pstate=pstate, watts=number(watts), fan=number(fan), temp=number(temp))
    if s["present"] and not s["name"] and not core.WIN and core.shutil.which("lspci"):
        out = core.run("lspci", "-d", "10de::0300", check=False).stdout
        if "[" in out:  # 例如 "GP104 [GeForce GTX 1080]"
            s["name"] = "NVIDIA " + out[out.rindex("[") + 1:out.rindex("]")]
    return s


def estimate(d, cpu_w):
    """按部件拆分整机功耗。gpu 为 None 表示读不到，不计入合计。"""
    ids = [x["id"] for x in d["disks"]]
    asleep = len(d["sleeping"] & set(ids))
    parts = {"cpu": cpu_w if cpu_w is not None else WIN_CPU_W,
             "gpu": d["watts"] if d["present"] else 0,
             "disk": asleep * DISK_STANDBY_W + (len(ids) - asleep) * DISK_IDLE_W,
             "base": BASE_W}
    total = sum(v for v in parts.values() if v is not None) / PSU_EFFICIENCY
    return parts, total


def load_log():
    try:
        with open(LOG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def add_log(entry):
    log = (load_log() + [entry])[-50:]
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1)


def verdict(log):
    """只用功率计读数比较显卡启用/禁用 (要求硬盘状态相同)。"""
    latest = {}
    for e in log:
        if e.get("wall_w"):
            latest[(e["asleep"], e["gpu_off"])] = e["wall_w"]
    for asleep in sorted({k[0] for k in latest}, reverse=True):
        on, off = latest.get((asleep, False)), latest.get((asleep, True))
        if on is not None and off is not None:
            if abs(on - off) < 1:
                return "Meter result: enabled and disabled differ by under 1 W", MUTED
            better, diff = ("Enabled", off - on) if on < off else ("Disabled", on - off)
            return f"Meter result: GPU {better} saves {diff:.0f} W", GREEN
    return "Enter a meter reading with the GPU on and off to compare", DIM


# ───────────────────────────── 界面 ──────────────────────────────

class Window(QWidget):
    finished = pyqtSignal(object, object, object)  # 回调, 结果, 异常: 从工作线程回到界面线程

    def __init__(self):
        super().__init__()
        self.data = None
        self.busy = ""
        self.loading = False
        self.reminded = None
        self.cpu_w = None
        self.gpu_name = "NVIDIA GeForce GTX"
        self.hits = []  # (区域, 动作)
        self.mouse = QPointF(-1, -1)
        self.setWindowTitle("EcoPower")
        screen = QApplication.primaryScreen().availableGeometry()
        self.scale = max(1.0, min(1.3, (screen.width() - 40) / W, (screen.height() - 80) / H))
        self.setFixedSize(int(W * self.scale), int(H * self.scale))
        self.setMouseTracking(True)
        self.finished.connect(lambda done, result, error: done(result, error))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(10000)
        self.tick()

    # ── 基础绘图 ──
    def text(self, p, x, y, s, size=13, color=TEXT, bold=False, align="l", width=600):
        font = QFont(FONT)
        font.setPixelSize({11: 13, 12: 14, 13: 15}.get(size, size))  # 小字号整体加大
        font.setBold(bold)
        p.setFont(font)
        p.setPen(QColor(color))
        s = p.fontMetrics().elidedText(s, Qt.ElideRight, int(width))
        left = {"l": x, "c": x - width / 2, "r": x - width}[align]
        flag = {"l": Qt.AlignLeft, "c": Qt.AlignHCenter, "r": Qt.AlignRight}[align]
        p.drawText(QRectF(left, y - size, width, size * 2), flag | Qt.AlignVCenter, s)

    def box(self, p, r, fill, radius=16, border=None):
        p.setPen(QPen(QColor(border), 1) if border else Qt.NoPen)
        p.setBrush(fill if isinstance(fill, QLinearGradient) else QColor(fill))
        p.drawRoundedRect(r, radius, radius)

    def card(self, p, x, y, w, h):
        g = QLinearGradient(x, y, x, y + h)
        g.setColorAt(0, QColor("#1a2338"))
        g.setColorAt(1, QColor("#141b2c"))
        self.box(p, QRectF(x, y, w, h), g, 18, "#27324b")

    def button(self, p, r, label, action, style="ghost"):
        enabled = not self.busy
        hover = enabled and r.contains(self.mouse)
        if style == "primary" and enabled:
            g = QLinearGradient(r.topLeft(), r.topRight())
            g.setColorAt(0, QColor("#34d399" if hover else "#10b981"))
            g.setColorAt(1, QColor("#22d3ee" if hover else "#06b6d4"))
            self.box(p, r, g, r.height() / 2)
            color = "#04241c"
        else:
            self.box(p, r, "#2c3853" if hover else "#222c44", r.height() / 2, "#3a476a")
            color = TEXT if enabled else DIM
        self.text(p, r.center().x(), r.center().y(), label, 13, color, True, "c", r.width())
        if enabled:
            self.hits.append((r, action))

    # ── 页面 ──
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        bg = QLinearGradient(0, 0, W, H)
        bg.setColorAt(0, QColor("#0b1020"))
        bg.setColorAt(1, QColor("#0f172a"))
        p.fillRect(self.rect(), bg)
        p.scale(self.scale, self.scale)
        self.hits = []
        if not self.data:
            self.text(p, W / 2, H / 2, "Reading hardware status...", 16, MUTED, align="c")
            return
        self.header(p)
        self.power_card(p)
        self.gpu_card(p)
        self.disk_cards(p)
        self.log_card(p)

    def header(self, p):
        d = self.data
        ids = [x["id"] for x in d["disks"]]
        eco = d["off"] and all(i in d["sleeping"] for i in ids)
        normal = not d["off"] and not d["sleeping"] & set(ids)

        g = QLinearGradient(24, 22, 68, 66)
        g.setColorAt(0, QColor("#10b981"))
        g.setColorAt(1, QColor("#06b6d4"))
        self.box(p, QRectF(24, 22, 44, 44), g, 13)
        bolt = QPainterPath(QPointF(49, 29))
        for x, y in ((37, 47), (45, 47), (42, 59), (55, 40), (47, 40)):
            bolt.lineTo(x, y)
        p.fillPath(bolt, QColor("#ffffff"))

        self.text(p, 82, 34, "EcoPower", 22, bold=True)
        mode, color = ("Eco", GREEN) if eco else ("Normal", BLUE) if normal else ("Partial eco", AMBER)
        self.box(p, QRectF(82, 50, 100, 24), "#1b2540", 11)
        self.text(p, 132, 62, mode, 11, color, True, "c", 100)
        note = self.busy or ("GPU change applies after restart" if d["pending"] else "Settings persist after reboot")
        self.text(p, 194, 62, note, 12, AMBER if self.busy or d["pending"] else DIM)
        if eco:
            self.button(p, QRectF(820, 24, 156, 42), "Back to normal", lambda: self.act("restore"))
        else:
            self.button(p, QRectF(820, 24, 156, 42), "⚡ Eco mode", self.go_eco, "primary")

    def power_card(self, p):
        d = self.data
        self.card(p, 24, 90, 360, 440)
        self.text(p, 46, 118, "Power estimate", 15, bold=True)
        self.text(p, 362, 118, "Whole PC", 11, DIM, align="r", width=120)

        parts, total = estimate(d, self.cpu_w)
        measured = self.cpu_w is not None or core.WIN
        ring = QRectF(119, 146, 170, 170)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#253049"), 14, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(ring, 0, 360 * 16)
        colors = {"cpu": BLUE, "gpu": VIOLET, "disk": AMBER, "base": "#64748b"}
        if measured:
            known = sum(v for v in parts.values() if v)
            angle = 90.0
            for key, value in parts.items():
                if not value:
                    continue
                span = 360 * value / known
                p.setPen(QPen(QColor(colors[key]), 14, Qt.SolidLine, Qt.FlatCap))
                p.drawArc(ring, int((angle - span + 1) * 16), int(max(span - 2, 0.5) * 16))
                angle -= span
            unknown = parts["gpu"] is None
            self.text(p, 204, 222, f"{'≥' if unknown else '≈'}{total:.0f}", 46, bold=True, align="c", width=160)
            self.text(p, 204, 262, "W without GPU" if unknown else "watts", 12, MUTED, align="c", width=160)
        else:
            self.text(p, 204, 224, "—", 40, DIM, True, "c", 160)
            self.text(p, 204, 262, "Press Measure below", 12, MUTED, align="c", width=160)

        rows = (("cpu", "Processor", "typical" if core.WIN else "measured"), ("gpu", "GPU", "measured"),
                ("disk", "Hard disks", "typical"), ("base", "Board & other", "typical"))
        for i, (key, label, source) in enumerate(rows):
            y = 344 + i * 26
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(colors[key]))
            p.drawEllipse(QPointF(52, y), 4, 4)
            self.text(p, 66, y, label, 13)
            value = parts[key]
            if key == "cpu" and not measured:
                value, source = None, "pending"
            if key == "gpu" and value is None:
                source = "unknown"
            self.text(p, 280, y, "—" if value is None else f"{value:.1f} W", 13, bold=True, align="r", width=90)
            self.text(p, 362, y, source, 11, DIM, align="r", width=70)
        if measured:
            self.text(p, 204, 452, f"{'At least' if parts['gpu'] is None else 'About'} {total * 0.72:.0f} kWh per month at idle", 12, MUTED, align="c", width=320)
        self.button(p, QRectF(46, 472, 316, 40), "Measure now (10 s)", self.measure)

    def gpu_card(self, p):
        d = self.data
        self.card(p, 400, 90, 576, 270)
        if d["name"]:
            self.gpu_name = d["name"]  # 禁用后读不到型号，沿用上次读到的
        self.text(p, 424, 118, "Graphics card", 11, DIM, True)
        self.text(p, 424, 142, self.gpu_name, 19, bold=True, width=330)
        if not d["present"]:
            self.text(p, 424, 200, "No NVIDIA GPU found", 13, MUTED)
            return

        self.box(p, QRectF(788, 112, 168, 38), "#0d1426", 19, "#2b3756")
        for x, label, off in ((792, "On", False), (872, "Off", True)):
            r = QRectF(x, 116, 80, 30)
            active = d["off"] == off
            if active:
                self.box(p, r, "#3b82f6" if not off else "#10b981", 15)
            self.text(p, r.center().x(), r.center().y(), label, 13, "#ffffff" if active else MUTED, True, "c", 80)
            if not active and not self.busy:
                self.hits.append((r, lambda o=off: self.set_gpu(o)))

        show = lambda v, unit: "—" if v is None else f"{v:.0f}{unit}"
        tiles = (("Power", "—" if d["watts"] is None else f"{d['watts']:.1f} W"), ("Temp", show(d["temp"], " °C")),
                 ("Fan", show(d["fan"], " %")), ("State", d["pstate"] or "—"))
        for i, (label, value) in enumerate(tiles):
            x = 424 + i * 134
            self.box(p, QRectF(x, 166, 124, 66), "#101828", 12)
            self.text(p, x + 14, 184, label, 11, DIM)
            self.text(p, x + 14, 211, value, 19, bold=True, width=104)

        if d["pending"]:
            self.text(p, 424, 258, "Saved. Restart to apply.", 13, AMBER, True)
            self.button(p, QRectF(806, 242, 150, 32), "Restart now", self.reboot)
        if d["off"]:
            lines = (("Off only unloads the driver. Fan and lights stay powered.", AMBER),
                     ("Draw is unreadable and may exceed idle. Check a wall meter.", MUTED),
                     ("For zero watts, shut down and remove the card.", MUTED))
        else:
            lines = (("The driver manages power and fan. Cable the monitor to the board.", MUTED),
                     ("✓ Monitor detected on the motherboard" if d["mb"] else "⚠ No monitor on the motherboard. Connect one first.",
                      GREEN if d["mb"] else AMBER))
        top = 286 if d["pending"] else 258
        for i, (line, color) in enumerate(lines):
            self.text(p, 424, top + i * 24, line, 12, color, width=532)

    def disk_cards(self, p):
        d = self.data
        if not d["disks"]:
            self.card(p, 400, 376, 576, 154)
            self.text(p, 424, 452, "No hard disks found", 13, MUTED)
        for i, disk in enumerate(d["disks"][:2]):
            x = 400 + i * 296
            asleep = disk["id"] in d["sleeping"]
            self.card(p, x, 376, 280, 154)
            color = BLUE if asleep else GREEN
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(color), 2))
            p.drawEllipse(QPointF(x + 36, 408), 15, 15)
            p.drawEllipse(QPointF(x + 36, 408), 4, 4)
            p.drawLine(QPointF(x + 39, 411), QPointF(x + 46, 418))
            self.text(p, x + 62, 400, disk["model"], 13, bold=True, width=204)
            self.text(p, x + 62, 420, f"{disk['size']} · {str(disk['tran']).upper()}", 11, DIM)
            names = ", ".join(os.path.basename(m) or m for m in disk["mounts"])
            status = (("Set to sleep, still mounted" if names else "Asleep · unmounted") if asleep else
                      f"Awake · {names}" if names else "Awake · not mounted")
            self.text(p, x + 20, 452, status, 12, color, width=244)
            self.button(p, QRectF(x + 20, 476, 240, 36), "Wake" if asleep else "Sleep",
                        lambda k=disk["id"], a=asleep: self.act("disk", "wake" if a else "sleep", k))

    def log_card(self, p):
        self.card(p, 24, 546, 952, 136)
        self.text(p, 46, 572, "History", 15, bold=True)
        log = load_log()
        message, color = verdict(log)
        self.text(p, 130, 573, message, 12, color, width=600)
        self.button(p, QRectF(752, 558, 204, 32), "Enter meter reading", self.record_wall)
        if not log:
            self.text(p, 46, 618, "No records yet. Press Measure now to add one.", 12, DIM)
        for i, e in enumerate(reversed(log[-3:])):
            y = 604 + i * 24
            self.text(p, 46, y, e["time"], 12, DIM)
            self.text(p, 190, y, f"GPU {'off' if e['gpu_off'] else 'on'} · {e['asleep']} disks asleep", 12)
            self.text(p, 430, y, f"estimate {'≥' if e['partial'] else '≈'}{e['est_w']:.0f} W", 12, MUTED)
            wall = e.get("wall_w")
            self.text(p, 590, y, f"meter {wall:.0f} W" if wall else "meter —", 12, GREEN if wall else DIM)
        self.text(p, 956, 660, "Undo all & uninstall", 11, DIM, align="r", width=200)
        if not self.busy:
            self.hits.append((QRectF(780, 648, 180, 24), self.uninstall))

    # ── 鼠标 ──
    def mouseMoveEvent(self, e):
        self.mouse = QPointF(e.pos()) / self.scale
        self.setCursor(Qt.PointingHandCursor if any(r.contains(self.mouse) for r, _ in self.hits)
                       else Qt.ArrowCursor)
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            for r, action in self.hits:
                if r.contains(QPointF(e.pos()) / self.scale):
                    action()
                    return

    # ── 动作 ──
    def background(self, work, done):
        def target():
            try:
                self.finished.emit(done, work(), None)
            except Exception as e:  # 任何错误都要回到界面上显示
                self.finished.emit(done, None, e)
        threading.Thread(target=target, daemon=True).start()

    def refresh(self, after=None):
        if self.loading:
            return
        self.loading = True

        def done(data, error):
            self.loading = False
            if error:
                QMessageBox.warning(self, "EcoPower", f"Could not read status: {error}")
                return
            self.data = data
            self.update()
            if after:
                after()
            if not data["pending"]:
                self.reminded = None
            elif not self.busy and self.reminded != data["off"]:
                self.reminded = data["off"]
                self.remind(data["off"])
        self.background(snapshot, done)

    def tick(self):
        if not self.busy:
            self.refresh()

    def privileged(self, args, message, on_success):
        if self.busy:
            return
        cmd = [sys.executable, "-I", "-X", "utf8", os.path.join(HERE, "ecopower.py"), *args]
        if not core.is_admin():
            cmd.insert(0, "pkexec")
        self.busy = message
        self.update()

        def work():
            flags = subprocess.CREATE_NO_WINDOW if core.WIN else 0
            return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", creationflags=flags)

        def done(result, error):
            self.busy = ""
            self.update()
            if error:
                QMessageBox.critical(self, "EcoPower", str(error))
            elif result.returncode == 126 and not core.WIN:
                pass  # 用户取消了授权
            elif result.returncode != 0:
                QMessageBox.critical(self, "EcoPower",
                                     (result.stderr or result.stdout).strip() or f"Failed ({result.returncode})")
            else:
                on_success(result.stdout)
                return
            self.refresh()
        self.background(work, done)

    def act(self, *args):
        def success(out):
            self.cpu_w = None  # 状态变了，旧的实测值作废
            self.refresh()
            if core.WIN and "restart required" in out:
                self.remind(" disabled" in out)
            elif args == ("uninstall",):
                QMessageBox.information(self, "EcoPower", "All settings undone. Any GPU change applies after a restart.")
        self.privileged(list(args), "Working... switching the GPU takes a minute or two", success)

    def log_entry(self, wall=None):
        d = self.data
        parts, total = estimate(d, self.cpu_w)
        add_log({"time": time.strftime("%m-%d %H:%M"), "gpu_off": d["off"] != d["pending"],  # 当前实际状态，不是待生效的设置
                 "asleep": len(d["sleeping"] & {x["id"] for x in d["disks"]}),
                 "est_w": round(total, 1), "partial": parts["gpu"] is None, "wall_w": wall})
        self.update()

    def measure(self):
        def success(out):
            self.cpu_w = json.loads(out.strip().splitlines()[-1])["cpu_w"]
            self.refresh(after=self.log_entry)
        self.privileged(["measure"], "Measuring power, please leave the PC idle...", success)

    def record_wall(self):
        watts, ok = QInputDialog.getDouble(self, "Meter reading", "Whole-PC draw shown on the wall meter (watts):",
                                           50, 1, 2000, 1)
        if ok:
            self.log_entry(watts)

    def confirm(self, title, message):
        return QMessageBox.question(self, title, message, QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) == QMessageBox.Yes

    def set_gpu(self, off):
        if off and not self.confirm("Disable GPU", "Fan and lights will stay on, and this may not save power.\nDisable anyway?"):
            return
        self.act("gpu", "off" if off else "on")

    def go_eco(self):
        if self.data["off"] or self.confirm("Eco mode", "This puts the hard disks to sleep and disables the GPU.\n"
                                            "Fan and lights will stay on, and this may not save power. Continue?"):
            self.act("eco")

    def remind(self, off):
        if self.confirm("Restart required", f"GPU set to {'off' if off else 'on'}. It applies after a restart.\n\n"
                        "Restart now? Save your work first."):
            self.restart()

    def restart(self):
        if core.WIN:
            cmd = ["shutdown", "/r", "/t", "0"]
        elif "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "") and core.shutil.which("gnome-session-quit"):
            cmd = ["gnome-session-quit", "--reboot"]  # 有程序阻止关机时，由系统对话框让用户决定
        else:
            cmd = ["systemctl", "reboot"]

        def done(result, error):
            if error or result.returncode != 0:
                QMessageBox.critical(self, "EcoPower", "Restart failed. Please restart from the system menu.\n\n"
                                     + str(error or result.stderr.strip()))
        self.background(lambda: subprocess.run(cmd, capture_output=True, text=True), done)

    def reboot(self):
        if self.confirm("EcoPower", "Restart the computer now? Save your work first."):
            self.restart()

    def uninstall(self):
        if self.confirm("EcoPower", "This wakes the disks, enables the GPU and removes the boot entry. Continue?"):
            self.act("uninstall")


def main():
    if "--self-check" in sys.argv:  # 打包后的冒烟测试，不开窗口、不碰硬件
        print(json.dumps({"status": "ok", "tool": "System01_EcoPower"}))
        return
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    app = QApplication(sys.argv)
    app.setFont(QFont(FONT, 13))  # 弹窗文字
    if core.WIN and not core.is_admin():
        QMessageBox.information(None, "EcoPower", "Please start with run_win.bat.")
        return
    window = Window()
    window.show()
    app.exec_()


if __name__ == "__main__":
    main()
