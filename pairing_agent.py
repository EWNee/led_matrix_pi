"""Handle incoming BlueZ pairing requests in the matrix program's terminal."""

import os
import sys
import termios

import dbus
import dbus.service
from gi.repository import GLib

from telemetry_protocol import SERVICE_UUID


AGENT_PATH = "/org/ledmatrix/pairing"
AGENT_INTERFACE = "org.bluez.Agent1"
ADAPTER_INTERFACE = "org.bluez.Adapter1"
PAIRING_SECONDS = 120
PROMPT_SECONDS = 30


class Rejected(dbus.DBusException):
    _dbus_error_name = "org.bluez.Error.Rejected"


class Canceled(dbus.DBusException):
    _dbus_error_name = "org.bluez.Error.Canceled"


class TerminalPairingAgent(dbus.service.Object):
    def __init__(self, bus, bluez, adapter_path):
        self.bluez = bluez
        self.adapter_path = adapter_path
        self.manager = dbus.Interface(bus.get_object(bluez, "/org/bluez"), "org.bluez.AgentManager1")
        self.properties = dbus.Interface(bus.get_object(bluez, adapter_path), "org.freedesktop.DBus.Properties")
        self.registered = False
        self.restore_pairable = False
        self.window = None
        self.prompt = None
        self.input_watch = None
        self.prompt_timer = None
        self.terminal_fd = sys.stdin.fileno()
        super().__init__(bus, AGENT_PATH)

    def start(self):
        was_pairable = self.properties.Get(ADAPTER_INTERFACE, "Pairable", timeout=3)
        self.manager.RegisterAgent(AGENT_PATH, "DisplayYesNo", timeout=3)
        self.registered = True
        self.manager.RequestDefaultAgent(AGENT_PATH, timeout=3)
        if not was_pairable:
            self.restore_pairable = True
            self.properties.Set(ADAPTER_INTERFACE, "Pairable", dbus.Boolean(True), timeout=3)
        self.window = GLib.timeout_add_seconds(PAIRING_SECONDS, self.window_elapsed)
        print(f"Bluetooth pairing is open for {PAIRING_SECONDS} seconds. Start pairing on your phone or PC.",
              flush=True)

    def close(self):
        if self.window is not None:
            GLib.source_remove(self.window)
            self.window = None
        self.finish_prompt(Canceled("Pairing window closed"))
        if self.restore_pairable:
            self.restore_pairable = False
            try:
                self.properties.Set(ADAPTER_INTERFACE, "Pairable", dbus.Boolean(False), timeout=3)
            except dbus.DBusException as error:
                print(f"Could not restore Bluetooth pairing setting: {error}", file=sys.stderr)
        if self.registered:
            self.registered = False
            try:
                self.manager.UnregisterAgent(AGENT_PATH, timeout=3)
            except dbus.DBusException as error:
                print(f"Could not unregister Bluetooth pairing: {error}", file=sys.stderr)
        if self.locations:
            self.remove_from_connection()

    def window_elapsed(self):
        self.window = None
        self.close()
        print("Bluetooth pairing window closed.", flush=True)
        return GLib.SOURCE_REMOVE

    def device_address(self, device, sender):
        if sender != self.bluez or self.window is None or not device.startswith(f"{self.adapter_path}/dev_"):
            raise Rejected("Pairing request is outside the active window or adapter")
        return device.rsplit("/dev_", 1)[1].replace("_", ":")

    def ask(self, message, reply, reject):
        if self.prompt is not None:
            raise Rejected("Another Bluetooth pairing request is pending")
        # Discard any answer typed before this particular request arrived.
        try:
            termios.tcflush(self.terminal_fd, termios.TCIFLUSH)
        except termios.error as error:
            raise Canceled("Pairing terminal is unavailable") from error
        self.prompt = (reply, reject)
        self.input_watch = GLib.io_add_watch(
            self.terminal_fd, GLib.PRIORITY_DEFAULT,
            GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR | GLib.IO_NVAL, self.read_answer,
        )
        self.prompt_timer = GLib.timeout_add_seconds(PROMPT_SECONDS, self.prompt_elapsed)
        print(f"{message} Type yes to approve [y/N].", flush=True)

    def read_answer(self, fd, condition):
        self.input_watch = None
        try:
            answer = os.read(fd, 1024) if condition & GLib.IO_IN else b""
        except OSError:
            answer = b""
        if answer.strip().lower() in (b"y", b"yes"):
            self.finish_prompt()
        else:
            self.finish_prompt(Rejected("Pairing declined at the terminal"))
        return GLib.SOURCE_REMOVE

    def prompt_elapsed(self):
        self.prompt_timer = None
        self.finish_prompt(Canceled("No answer at the pairing terminal"))
        print("Bluetooth pairing request timed out.", flush=True)
        return GLib.SOURCE_REMOVE

    def finish_prompt(self, error=None):
        if self.input_watch is not None:
            GLib.source_remove(self.input_watch)
            self.input_watch = None
        if self.prompt_timer is not None:
            GLib.source_remove(self.prompt_timer)
            self.prompt_timer = None
        if self.prompt is not None:
            reply, reject = self.prompt
            self.prompt = None
            if error is None:
                reply()
            else:
                reject(error)

    @dbus.service.method(AGENT_INTERFACE, in_signature="ou", out_signature="",
                         sender_keyword="sender", async_callbacks=("reply", "reject"))
    def RequestConfirmation(self, device, passkey, sender, reply, reject):
        address = self.device_address(device, sender)
        self.ask(f"Pair with {address}? Check that {passkey:06d} matches the other device.", reply, reject)

    @dbus.service.method(AGENT_INTERFACE, in_signature="o", out_signature="",
                         sender_keyword="sender", async_callbacks=("reply", "reject"))
    def RequestAuthorization(self, device, sender, reply, reject):
        address = self.device_address(device, sender)
        self.ask(f"Pair with {address}? Approve only if you just started pairing.", reply, reject)

    @dbus.service.method(AGENT_INTERFACE, in_signature="ouq", out_signature="", sender_keyword="sender")
    def DisplayPasskey(self, device, passkey, entered, sender):
        address = self.device_address(device, sender)
        if entered == 0:
            print(f"Enter Bluetooth pairing code {passkey:06d} on {address}.", flush=True)

    @dbus.service.method(AGENT_INTERFACE, in_signature="os", out_signature="", sender_keyword="sender")
    def AuthorizeService(self, device, uuid, sender):
        self.device_address(device, sender)
        if uuid.lower() != SERVICE_UUID:
            raise Rejected("Only the LED matrix service is handled by this pairing agent")

    @dbus.service.method(AGENT_INTERFACE, in_signature="", out_signature="", sender_keyword="sender")
    def Cancel(self, sender):
        if sender == self.bluez:
            self.finish_prompt(Canceled("BlueZ canceled pairing"))

    @dbus.service.method(AGENT_INTERFACE, in_signature="", out_signature="", sender_keyword="sender")
    def Release(self, sender):
        if sender == self.bluez:
            self.registered = False
            self.close()
