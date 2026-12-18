import ipaddress
import socket
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
    QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget)

from .. import system
from ..client import SyncClient
from ..clock import SystemClock
from ..config import (APP_NAME, APP_VERSION, EXCELLENT_MS, GOOD_MS, NTP_PORT,
                      SYNC_INTERVAL_S, UPSTREAM_NTP_HOST, UPSTREAM_NTP_PORT,
                      UPSTREAM_SYNC_INTERVAL_S)
from ..discovery import find_masters
from ..master import MasterServer
from .styles import QSS

LOG_COLORS = {"info": "#cbd5e1", "ok": "#4ade80", "warn": "#fbbf24", "error": "#f87171"}


class Bridge(QObject):
    """Lets background threads talk to the window safely."""
    event = Signal(str, str)
    client_state = Signal(dict)


class Job(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as e:      # shown to the user
            self.failed.emit(str(e))


def accuracy_text(ms):
    if ms is None:
        return "-", "idle"
    a = abs(ms)
    if a <= EXCELLENT_MS:
        return "Excellent", "ok"
    if a <= GOOD_MS:
        return "Good", "wait"
    return "Poor", "bad"


def set_state(widget, state):
    widget.setProperty("state", state)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def card():
    frame = QFrame()
    frame.setObjectName("card")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(18, 14, 18, 14)
    lay.setSpacing(6)
    return frame, lay


def label(text, name=None):
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    return lbl


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("%s  v%s" % (APP_NAME, APP_VERSION))
        self.resize(1060, 820)
        self.setMinimumSize(960, 720)
        self.setStyleSheet(QSS)
        self.clock = SystemClock()
        self.settings = system.load_settings()
        self.bridge = Bridge()
        self.bridge.event.connect(self.log)
        self.bridge.client_state.connect(self.on_client_state)
        self.master = None
        self.master_sync = None
        self.client = None
        self.role = None
        self.w32_paused = False
        self.jobs = set()
        self.ips = system.local_ipv4_addresses()
        self.busy = False
        self._build()
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.tick_clock)
        self.clock_timer.start(33)
        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self.poll_master)
        self.poll_timer.start(1000)
        self.log("info", "Welcome. Pick a role: Master (the PC whose time everyone copies) "
                         "or Client (follows the master).")
        if not system.is_admin():
            self.log("warn", "Not running as Administrator - master and client clock sync need it.")
        self.select_role(self.settings.get("role") or "client")

    # ------------------------------------------------------------------ build
    def _build(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(22, 18, 22, 18)
        outer.setSpacing(12)

        # header
        head = QHBoxLayout()
        box = QVBoxLayout()
        box.setSpacing(0)
        box.addWidget(label(APP_NAME, "title"))
        head.addLayout(box)
        head.addStretch()
        self.admin_btn = QPushButton("Restart as Administrator")
        self.admin_btn.setObjectName("warnbtn")
        self.admin_btn.clicked.connect(self.restart_admin)
        head.addWidget(self.admin_btn)
        outer.addLayout(head)
        self.refresh_admin_controls()

        # info cards
        info = QHBoxLayout()
        info.setSpacing(12)
        c1, l1 = card()
        l1.addWidget(label("THIS PC", "caption"))
        l1.addWidget(label(socket.gethostname(), "bigvalue"))
        l1.addWidget(label("LOCAL IP ADDRESS", "caption"))
        iprow = QHBoxLayout()
        self.ip_combo = QComboBox()
        self.ip_combo.setObjectName("ipbox")
        self.ip_combo.addItems(self.ips)
        iprow.addWidget(self.ip_combo, 1)
        copy = QPushButton("Copy")
        copy.clicked.connect(self.copy_ip)
        iprow.addWidget(copy)
        l1.addLayout(iprow)
        info.addWidget(c1, 5)

        c2, l2 = card()
        l2.addWidget(label("THIS PC'S CLOCK (LIVE)", "caption"))
        self.clock_lbl = label("--:--:--.---", "clock")
        l2.addWidget(self.clock_lbl)
        info.addWidget(c2, 5)

        c3, l3 = card()
        l3.addWidget(label("STATUS", "caption"))
        self.role_badge = label("No role chosen", "badge")
        set_state(self.role_badge, "idle")
        l3.addWidget(self.role_badge, 0, Qt.AlignLeft)
        self.status_lbl = label("Not running", "bigvalue")
        self.status_lbl.setWordWrap(True)
        l3.addWidget(self.status_lbl)
        l3.addStretch()
        info.addWidget(c3, 4)
        outer.addLayout(info)

        # role switch
        seg = QHBoxLayout()
        seg.setSpacing(10)
        self.btn_master = QPushButton("MASTER   -   this PC is the time source")
        self.btn_client = QPushButton("CLIENT   -   this PC copies the master")
        self.group = QButtonGroup(self)
        for i, b in enumerate((self.btn_master, self.btn_client)):
            b.setObjectName("seg")
            b.setCheckable(True)
            self.group.addButton(b, i)
            seg.addWidget(b)
        self.btn_master.clicked.connect(lambda: self.select_role("master"))
        self.btn_client.clicked.connect(lambda: self.select_role("client"))
        outer.addLayout(seg)

        # role pages
        self.pages = QStackedWidget()
        self.pages.addWidget(self._master_page())
        self.pages.addWidget(self._client_page())
        outer.addWidget(self.pages, 1)

        # activity log
        logc, ll = card()
        top = QHBoxLayout()
        top.addWidget(label("ACTIVITY LOG", "caption"))
        top.addStretch()
        for text, fn in (("Clear", self.clear_log), ("Save...", self.save_log)):
            b = QPushButton(text)
            b.setStyleSheet("padding: 4px 12px;")
            b.clicked.connect(fn)
            top.addWidget(b)
        ll.addLayout(top)
        self.log_view = QTextEdit()
        self.log_view.setObjectName("log")
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(120)
        self.log_view.setMaximumHeight(170)
        ll.addWidget(self.log_view)
        outer.addWidget(logc)

    def _master_page(self):
        frame, lay = card()
        lay.addWidget(label("MASTER PC", "caption"))
        row = QHBoxLayout()
        self.master_btn = QPushButton("Start Master")
        self.master_btn.setObjectName("primary")
        self.master_btn.clicked.connect(self.toggle_master)
        row.addWidget(self.master_btn)
        self.served_lbl = label("Requests served: 0", "stat")
        row.addWidget(self.served_lbl)
        lay.addLayout(row)
        relay_row = QHBoxLayout()
        self.master_relay = QCheckBox("Relay this master to devices on other networks")
        self.master_relay.setChecked(bool(self.settings.get("master_relay", False)))
        relay_row.addWidget(self.master_relay)
        relay_row.addWidget(QLabel("Relay host"))
        self.master_relay_host = QLineEdit(self.settings.get("relay_host", ""))
        self.master_relay_host.setPlaceholderText("relay.example.net")
        relay_row.addWidget(self.master_relay_host, 1)
        relay_row.addWidget(QLabel("Token"))
        self.master_relay_token = QLineEdit(self.settings.get("relay_token", ""))
        self.master_relay_token.setEchoMode(QLineEdit.Password)
        relay_row.addWidget(self.master_relay_token, 1)
        lay.addLayout(relay_row)
        lay.addWidget(label("CONNECTED CLIENTS", "caption"))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Computer", "IP address", "Offset from master", "Accuracy", "Last seen"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setAlternatingRowColors(True)
        lay.addWidget(self.table, 1)
        return frame

    def _client_page(self):
        frame, lay = card()
        lay.addWidget(label("CLIENT CONNECTION", "caption"))
        relay_row = QHBoxLayout()
        relay_row.addWidget(QLabel("Relay host"))
        self.relay_host_input = QLineEdit(self.settings.get("relay_host", ""))
        self.relay_host_input.setPlaceholderText("relay.example.net")
        relay_row.addWidget(self.relay_host_input, 1)
        lay.addLayout(relay_row)
        row = QHBoxLayout()
        self.ip_input = QLineEdit(self.settings.get("master_ip", ""))
        self.ip_input.setPlaceholderText("Master PC IP address, e.g. 192.168.1.10")
        self.ip_input.returnPressed.connect(self.toggle_client)
        row.addWidget(self.ip_input, 1)
        self.find_btn = QPushButton("Find Master")
        self.find_btn.clicked.connect(self.find_master)
        row.addWidget(self.find_btn)
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setObjectName("primary")
        self.connect_btn.clicked.connect(self.toggle_client)
        row.addWidget(self.connect_btn)
        lay.addLayout(row)

        self.link_lbl = label("Connected to master:  NO", "link")
        set_state(self.link_lbl, "bad")
        lay.addWidget(self.link_lbl)

        grid = QGridLayout()
        grid.setHorizontalSpacing(30)
        self.stat = {}
        for col, (key, title) in enumerate((("offset", "OFFSET FROM MASTER"),
                                            ("accuracy", "ACCURACY"),
                                            ("delay", "NETWORK ROUND TRIP"),
                                            ("last", "LAST SYNC"),
                                            ("count", "SYNC CHECKS"))):
            grid.addWidget(label(title, "caption"), 0, col)
            self.stat[key] = label("-", "stat")
            grid.addWidget(self.stat[key], 1, col)
        lay.addLayout(grid)

        opts = QHBoxLayout()
        opts.addWidget(QLabel("Check the master every"))
        self.interval = QDoubleSpinBox()
        self.interval.setRange(0.5, 30)
        self.interval.setSingleStep(0.5)
        self.interval.setSuffix(" s")
        self.interval.setValue(float(self.settings.get("interval", SYNC_INTERVAL_S)))
        opts.addWidget(self.interval)
        opts.addSpacing(20)
        self.pause_w32 = QCheckBox("Pause Windows Time service while connected (recommended)")
        self.pause_w32.setChecked(bool(self.settings.get("pause_w32", True)))
        opts.addWidget(self.pause_w32)
        opts.addStretch()
        lay.addLayout(opts)
        lay.addStretch()
        return frame

    # --------------------------------------------------------------- helpers
    def selected_ip(self):
        return self.ip_combo.currentText() or "this PC's IP"

    def copy_ip(self):
        QApplication.clipboard().setText(self.selected_ip())
        self.log("info", "Copied %s to clipboard." % self.selected_ip())

    def refresh_admin_controls(self):
        ok = system.is_admin()
        self.admin_btn.setVisible(not ok and system.IS_WINDOWS)

    def restart_admin(self):
        if system.relaunch_as_admin():
            QApplication.quit()
        else:
            QMessageBox.warning(self, "Administrator",
                                "Could not restart as Administrator. Right-click the program "
                                "and choose 'Run as administrator'.")

    def run_job(self, fn, ok, fail=None):
        job = Job(fn, self)
        self.jobs.add(job)
        job.done.connect(ok)
        job.failed.connect(fail or (lambda m: self.fail("Error", m)))
        job.finished.connect(lambda: self.jobs.discard(job))
        job.start()

    def fail(self, title, message):
        self.log("error", "%s: %s" % (title, message))
        QMessageBox.critical(self, title, message)

    def set_busy(self, busy):
        self.busy = busy
        for w in (self.master_btn, self.connect_btn, self.find_btn):
            w.setEnabled(not busy)
        self.update_role_buttons()

    def update_role_buttons(self):
        locked = self.busy or self.master is not None or self.client is not None
        self.btn_master.setEnabled(not locked)
        self.btn_client.setEnabled(not locked)

    def select_role(self, role):
        self.pages.setCurrentIndex(0 if role == "master" else 1)
        (self.btn_master if role == "master" else self.btn_client).setChecked(True)
        if self.master is None and self.client is None:
            self.role = None
            set_state(self.role_badge, "idle")
            self.role_badge.setText("Selected: %s" % role.capitalize())
            self.status_lbl.setText("Not running")
        self.settings["role"] = role
        system.save_settings(self.settings)

    def set_status(self, role, text, state):
        self.role_badge.setText(role)
        set_state(self.role_badge, state)
        self.status_lbl.setText(text)

    # ---------------------------------------------------------------- master
    def toggle_master(self):
        if self.master is None:
            self.start_master()
        else:
            self.stop_master()

    def start_master(self):
        if not system.is_admin():
            self.log("warn", "Not Administrator: firewall access may be limited and master clock sync needs it.")
        relay_enabled = self.master_relay.isChecked()
        relay_host = self.master_relay_host.text().strip()
        relay_token = self.master_relay_token.text().strip() or None
        self.settings.update(master_relay=relay_enabled, relay_host=relay_host,
                             relay_token=relay_token)
        system.save_settings(self.settings)
        self.set_busy(True)
        self.log("info", "Starting master...")

        def prep():
            try:
                system.ensure_firewall()
                return None
            except Exception as e:
                return str(e)

        def after(fw_error):
            if fw_error:
                self.log("warn", "Firewall rule not added (%s). Allow the program if Windows asks." % fw_error)
            try:
                server = MasterServer(
                    self.clock,
                    lambda lvl, msg: self.bridge.event.emit(lvl, msg),
                    relay_host=relay_host if relay_enabled else None,
                    relay_token=relay_token)
                server.start()
            except OSError as e:
                self.set_busy(False)
                self.fail("Cannot start master",
                          "Ports %d / %d are busy or blocked.\n\n%s" % (NTP_PORT, NTP_PORT + 1, e))
                return
            self.master = server
            self.master_sync = SyncClient(
                self.clock,
                on_event=lambda lvl, msg: self.bridge.event.emit(lvl, msg),
                ntp_port=UPSTREAM_NTP_PORT,
                control_port=None,
                peer_name="NTP server")
            self.master_sync.start(UPSTREAM_NTP_HOST, UPSTREAM_SYNC_INTERVAL_S)
            self.master_btn.setText("Stop Master")
            self.master_btn.setObjectName("danger")
            self.master_btn.setStyle(self.master_btn.style())
            self.set_status("MASTER", "Serving time", "ok")
            self.log("ok", "Master started on %s (time port %d)." % (self.selected_ip(), NTP_PORT))
            self.log("info", "Syncing master clock from %s (UDP %d)."
                     % (UPSTREAM_NTP_HOST, UPSTREAM_NTP_PORT))
            if relay_enabled:
                self.log("info", "Cross-network relay enabled: %s" % relay_host)
            self.set_busy(False)

        self.run_job(prep, after)

    def stop_master(self):
        if self.master_sync:
            self.master_sync.stop()
            self.master_sync = None
        self.master.stop()
        self.master = None
        self.master_btn.setText("Start Master")
        self.master_btn.setObjectName("primary")
        self.master_btn.setStyle(self.master_btn.style())
        self.table.setRowCount(0)
        self.served_lbl.setText("Requests served: 0")
        self.select_role("master")
        self.update_role_buttons()
        self.log("info", "Master stopped.")

    def poll_master(self):
        if self.master is None:
            return
        self.served_lbl.setText("Requests served: %d" % self.master.requests)
        rows = self.master.snapshot()
        self.table.setRowCount(len(rows))
        for r, c in enumerate(rows):
            off = c.get("offset_ms")
            acc, _ = accuracy_text(off)
            values = [c["name"], c["ip"],
                      "waiting..." if off is None else "%+.3f ms" % off, acc,
                      "%.0f s ago" % c["age"] if c["age"] >= 1 else "just now"]
            for col, v in enumerate(values):
                item = QTableWidgetItem(v)
                item.setTextAlignment(Qt.AlignCenter if col else Qt.AlignVCenter | Qt.AlignLeft)
                self.table.setItem(r, col, item)
        if rows:
            self.status_lbl.setText("%d client%s connected" % (len(rows), "" if len(rows) == 1 else "s"))
        else:
            self.status_lbl.setText("Serving time - no clients yet")

    # ---------------------------------------------------------------- client
    def find_master(self):
        self.set_busy(True)
        self.log("info", "Searching the network for a master PC...")
        ips = list(self.ips)
        relay_host = self.relay_host_input.text().strip()
        relay_hosts = [relay_host] if relay_host else None
        self.run_job(lambda: find_masters(ips, relay_hosts=relay_hosts), self.masters_found,
                     lambda m: (self.set_busy(False), self.fail("Search failed", m)))

    def masters_found(self, found):
        self.set_busy(False)
        if not found:
            self.log("warn", "No master found. Is the master started? Same Wi-Fi/LAN? Or type its IP.")
            QMessageBox.information(self, "No master found",
                                    "No master PC answered.\n\nCheck that the master is started and on "
                                    "the same network, or type the master's IP address manually.")
            return
        chosen = found[0]
        if len(found) > 1:
            names = ["%s  (%s)" % (m["name"], m["ip"]) for m in found]
            pick, ok = QInputDialog.getItem(self, "Several masters found", "Choose one:", names, 0, False)
            if not ok:
                return
            chosen = found[names.index(pick)]
        self.log("ok", "Found master %s (%s)." % (chosen["name"], chosen["ip"]))
        self.ip_input.setText(chosen["ip"])
        answer = QMessageBox.question(
            self, "Master found",
            "Master PC found:\n\n    %s   (%s)\n\nConnect to this master and sync this PC's time?"
            % (chosen["name"], chosen["ip"]), QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if answer == QMessageBox.Yes:
            self.toggle_client()
        else:
            self.log("info", "Connection declined.")

    def toggle_client(self):
        if self.client is None:
            self.connect_client()
        else:
            self.disconnect_client()

    def connect_client(self):
        raw = self.ip_input.text().strip()
        relay_host = self.relay_host_input.text().strip()
        if relay_host and not raw:
            raw = relay_host
        try:
            ip = str(ipaddress.IPv4Address(raw))
        except ValueError:
            try:
                ip = socket.gethostbyname(raw)
                ipaddress.IPv4Address(ip)
            except (OSError, socket.gaierror, ipaddress.AddressValueError):
                QMessageBox.warning(self, "Master IP",
                                    "Enter a valid master IP or relay hostname.")
                return
        if ip in self.ips:
            QMessageBox.warning(self, "Master IP", "That is this PC's own IP. Enter the MASTER PC's IP.")
            return
        if system.IS_WINDOWS and not system.is_admin():
            if QMessageBox.question(self, "Administrator needed",
                                    "Changing the clock needs Administrator rights.\n\n"
                                    "Restart the program as Administrator now?") == QMessageBox.Yes:
                self.restart_admin()
            return
        interval = self.interval.value()
        pause = self.pause_w32.isChecked()
        self.settings.update(master_ip=ip, interval=interval, pause_w32=pause,
                             relay_host=relay_host)
        system.save_settings(self.settings)
        self.set_busy(True)
        self.log("info", "Connecting to master %s..." % ip)

        def prep():
            notes = []
            try:
                system.ensure_firewall()
            except Exception as e:
                notes.append("Firewall rule not added (%s)." % e)
            paused = False
            if pause and system.w32time_running():
                system.stop_w32time()
                paused = True
                notes.append("Windows Time service paused (so it cannot fight this app).")
            return paused, notes

        def after(result):
            paused, notes = result
            self.w32_paused = self.w32_paused or paused
            for n in notes:
                self.log("info", n)
            self.client = SyncClient(
                self.clock,
                on_event=lambda lvl, msg: self.bridge.event.emit(lvl, msg),
                on_state=lambda st: self.bridge.client_state.emit(st))
            self.client.start(ip, interval)
            self.connect_btn.setText("Disconnect")
            self.connect_btn.setObjectName("danger")
            self.connect_btn.setStyle(self.connect_btn.style())
            self.ip_input.setEnabled(False)
            self.relay_host_input.setEnabled(False)
            self.interval.setEnabled(False)
            self.pause_w32.setEnabled(False)
            self.set_link("wait")
            self.set_status("CLIENT", "Connecting to %s..." % ip, "wait")
            self.set_busy(False)

        self.run_job(prep, after, lambda m: (self.set_busy(False), self.fail("Connect failed", m)))

    def disconnect_client(self):
        client, self.client = self.client, None
        self.set_busy(True)

        def work():
            client.stop()
            if self.w32_paused:
                system.start_w32time()
            return None

        def after(_):
            if self.w32_paused:
                self.log("info", "Windows Time service restarted.")
                self.w32_paused = False
            self.connect_btn.setText("Connect")
            self.connect_btn.setObjectName("primary")
            self.connect_btn.setStyle(self.connect_btn.style())
            self.ip_input.setEnabled(True)
            self.relay_host_input.setEnabled(True)
            self.interval.setEnabled(True)
            self.pause_w32.setEnabled(True)
            self.set_link("bad")
            for k in self.stat:
                self.stat[k].setText("-")
            self.select_role("client")
            self.set_busy(False)
            self.log("info", "Disconnected from master.")

        self.run_job(work, after, lambda m: (self.set_busy(False), self.fail("Disconnect failed", m)))

    def set_link(self, state):
        text = {"ok": "YES", "bad": "NO", "wait": "CONNECTING..."}[state]
        self.link_lbl.setText("Connected to master:  " + text)
        set_state(self.link_lbl, state)

    def on_client_state(self, st):
        if self.client is None:
            return
        if not st.get("connected"):
            self.set_link("bad")
            self.set_status("CLIENT", "Master not reachable", "bad")
            return
        self.set_link("ok")
        off = st["offset_ms"]
        acc, acc_state = accuracy_text(off)
        self.stat["offset"].setText("%+.3f ms" % off)
        self.stat["accuracy"].setText(acc)
        self.stat["delay"].setText("%.2f ms" % st["delay_ms"])
        self.stat["last"].setText(datetime.fromtimestamp(st["last_sync"]).strftime("%H:%M:%S"))
        self.stat["count"].setText(str(st["syncs"]))
        self.set_status("CLIENT", "Synced with %s" % self.client.master_ip,
                        "ok" if acc_state != "bad" else "wait")

    # ------------------------------------------------------------------ misc
    def tick_clock(self):
        dt = datetime.fromtimestamp(self.clock.now())
        self.clock_lbl.setText("%s.%03d" % (dt.strftime("%H:%M:%S"), dt.microsecond // 1000))

    def log(self, level, message):
        stamp = datetime.now().strftime("%H:%M:%S")
        color = LOG_COLORS.get(level, "#cbd5e1")
        safe = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.log_view.append('<span style="color:#64748b">[%s]</span> '
                             '<span style="color:%s">%s</span>' % (stamp, color, safe))

    def clear_log(self):
        self.log_view.clear()

    def save_log(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save activity log", "ntp_sync_log.txt", "Text (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.log_view.toPlainText())

    def closeEvent(self, event):
        if self.master_sync:
            self.master_sync.stop()
        if self.master:
            self.master.stop()
        if self.client:
            self.client.stop()
        if self.w32_paused:
            system.start_w32time()
        event.accept()
