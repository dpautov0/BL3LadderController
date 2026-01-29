import sys
import socket
import threading
import time

from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QComboBox, QLineEdit, QGroupBox, QTextEdit
)
from PyQt5.QtCore import Qt, pyqtSignal, QObject
from PyQt5.QtGui import QFont


PORT = 5002
TERM = b"\r\n"


class ConsoleSignals(QObject):
    message = pyqtSignal(str)


class MotorController:
    def __init__(self, console_signal):
        self.sock = None
        self.rx_thread = None
        self.connected = False
        self.last_command = ""
        self.console = console_signal

    def connect(self, ip):
        self.console.emit(f"Connecting to {ip}:{PORT}...")
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.connect((ip, PORT))
        self.connected = True

        self.rx_thread = threading.Thread(target=self.rx_loop, daemon=True)
        self.rx_thread.start()

        self.send_command("SYS")
        self.send_command("PROG0")
        self.send_command("PROG0 RUN")

        self.console.emit("Connected to motor controller.")

    def rx_loop(self):
        buffer = ""
        try:
            while True:
                data = self.sock.recv(4096)
                if not data:
                    self.console.emit("Connection closed by controller.")
                    break

                buffer += data.decode("ascii", errors="ignore")

                while "\r" in buffer or "\n" in buffer:
                    if "\r" in buffer:
                        line, buffer = buffer.split("\r", 1)
                    else:
                        line, buffer = buffer.split("\n", 1)

                    stripped = line.strip()
                    if not stripped:
                        continue
                    if stripped.endswith(">"):
                        continue
                    if stripped == self.last_command:
                        continue

                    self.console.emit(f"Controller: {stripped}")

        except Exception as e:
            self.console.emit(f"RX error: {e}")

    def send_command(self, cmd, delay=0.05):
        if not self.connected:
            return
        self.last_command = cmd
        self.console.emit(f"Sending to motor controller: {cmd}")
        self.sock.sendall(cmd.encode("ascii") + TERM)
        time.sleep(delay)

    def move_motor(self, axis, position):
        cmd = f"{axis.upper()} {position}"
        self.send_command(cmd)


class AxisControl(QWidget):
    def __init__(self, axis, step_selector, controller):
        super().__init__()

        self.axis = axis
        self.step_selector = step_selector
        self.controller = controller
        self.position = 0.0

        pos_font = QFont()
        pos_font.setPointSize(16)
        pos_font.setBold(True)

        btn_font = QFont()
        btn_font.setPointSize(14)
        btn_font.setBold(True)

        self.position_label = QLabel(self.text())
        self.position_label.setAlignment(Qt.AlignCenter)
        self.position_label.setFont(pos_font)

        self.minus = QPushButton("−")
        self.plus = QPushButton("+")

        for b in (self.minus, self.plus):
            b.setFont(btn_font)
            b.setMinimumHeight(40)

        self.input = QLineEdit()
        self.input.setPlaceholderText(f"Set {axis.upper()} position")
        self.send = QPushButton("Send")
        self.send.setFont(btn_font)

        self.minus.clicked.connect(self.jog_minus)
        self.plus.clicked.connect(self.jog_plus)
        self.send.clicked.connect(self.send_manual)
        self.input.returnPressed.connect(self.send_manual)

        jog = QHBoxLayout()
        jog.addWidget(self.minus)
        jog.addWidget(self.plus)

        manual = QHBoxLayout()
        manual.addWidget(self.input)
        manual.addWidget(self.send)

        layout = QVBoxLayout()
        layout.addWidget(self.position_label)
        layout.addLayout(jog)
        layout.addLayout(manual)

        box = QGroupBox(f"Axis {axis.upper()}")
        box.setLayout(layout)

        main = QVBoxLayout()
        main.addWidget(box)
        self.setLayout(main)

        self.setEnabled(False)

    def text(self):
        return f"{self.axis.upper()} = {self.position:.4f}"

    def step(self):
        return float(self.step_selector.currentText())

    def update(self, pos):
        self.position = pos
        self.position_label.setText(self.text())
        self.controller.move_motor(self.axis, pos)

    def jog_plus(self):
        self.update(self.position + self.step())

    def jog_minus(self):
        self.update(self.position - self.step())

    def send_manual(self):
        try:
            self.update(float(self.input.text()))
            self.input.clear()
        except ValueError:
            self.input.setText("Invalid")


class JogGUI(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("XYZ Motor Jog Control")

        self.console_signals = ConsoleSignals()
        self.console_signals.message.connect(self.log)

        self.controller = MotorController(self.console_signals.message)

        font = QFont()
        font.setPointSize(12)
        font.setBold(True)

        self.ip_input = QLineEdit("192.168.100.1")
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setFont(font)
        self.connect_btn.clicked.connect(self.connect)

        ip_layout = QHBoxLayout()
        ip_layout.addWidget(QLabel("Controller IP"))
        ip_layout.addWidget(self.ip_input)
        ip_layout.addWidget(self.connect_btn)

        note = QLabel("Note: Make sure your IP address and subnet are correct.")
        note.setStyleSheet("color: gray;")

        self.step_selector = QComboBox()
        self.step_selector.addItems(["0.01", "0.1", "1", "10"])
        self.step_selector.setCurrentText("1")

        step_layout = QHBoxLayout()
        step_layout.addWidget(QLabel("Step Size"))
        step_layout.addWidget(self.step_selector)
        step_layout.addStretch()

        self.x = AxisControl("x", self.step_selector, self.controller)
        self.y = AxisControl("y", self.step_selector, self.controller)
        self.z = AxisControl("z", self.step_selector, self.controller)

        self.console = QTextEdit()
        self.console.setReadOnly(True)
        self.console.setMinimumHeight(150)

        self.console_input = QLineEdit()
        self.console_input.setPlaceholderText("Send raw command to controller")
        self.console_input.returnPressed.connect(self.send_raw)

        layout = QVBoxLayout()
        layout.addLayout(ip_layout)
        layout.addWidget(note)
        layout.addLayout(step_layout)
        layout.addWidget(self.x)
        layout.addWidget(self.y)
        layout.addWidget(self.z)
        layout.addWidget(QLabel("Console"))
        layout.addWidget(self.console)
        layout.addWidget(self.console_input)

        self.setLayout(layout)

    def log(self, msg):
        self.console.append(msg)

    def connect(self):
        try:
            self.controller.connect(self.ip_input.text())
            self.x.setEnabled(True)
            self.y.setEnabled(True)
            self.z.setEnabled(True)
        except Exception as e:
            self.log(f"Connection error: {e}")

    def send_raw(self):
        cmd = self.console_input.text().strip()
        if cmd:
            self.controller.send_command(cmd)
            self.console_input.clear()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = JogGUI()
    win.show()
    sys.exit(app.exec_())
