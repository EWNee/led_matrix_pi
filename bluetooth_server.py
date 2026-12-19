"""Expose the matrix as a Bluetooth LE peripheral through Linux BlueZ."""

import struct
import zlib

from protocol import (
    MEDIA_UUID, PAGE_COMMAND, PAGE_CONTROL_UUID,
    PROTOCOL_VERSION, SERVICE_UUID, TELEMETRY_UUID,
)


def start_bluetooth(app):
    try:
        import dbus
        from dbus.service import Object, method, signal
        from dbus.mainloop.glib import DBusGMainLoop
    except ImportError:
        return None

    telemetry = app.telemetry
    exported = {}
    properties = "org.freedesktop.DBus.Properties"
    object_manager = "org.freedesktop.DBus.ObjectManager"
    gatt_manager = "org.bluez.GattManager1"
    advertising_manager = "org.bluez.LEAdvertisingManager1"
    characteristic = "org.bluez.GattCharacteristic1"
    advertisement = "org.bluez.LEAdvertisement1"
    app_path = "/org/ledmatrix/telemetry"
    service_path = f"{app_path}/service"
    ad_path = "/org/ledmatrix/advertisement"

    def receive(uuid, peer, packet):
        if uuid == TELEMETRY_UUID:
            telemetry.receive(packet)
        elif uuid == MEDIA_UUID:
            app.media.receive(peer, packet)
        elif uuid == PAGE_CONTROL_UUID:
            version, step = PAGE_COMMAND.unpack(packet)
            if version != PROTOCOL_VERSION or step not in (-1, 1):
                raise ValueError("Invalid page command")
            app.change_page(step)

    class Application(Object):
        @method(object_manager, out_signature="a{oa{sa{sv}}}")
        def GetManagedObjects(self):
            return exported

    class ExportedObject(Object):
        def __init__(self, path, interface, values):
            super().__init__(bus, path)
            self.interfaces = {interface: values}
            if path != ad_path:
                exported[path] = self.interfaces

        @method(properties, in_signature="s", out_signature="a{sv}")
        def GetAll(self, interface):
            return self.interfaces.get(interface, {})

    def check_sender(sender, options=None):
        options = options or {}
        if sender != bluez or options.get("offset") or options.get("prepare-authorize"):
            raise dbus.DBusException("Not permitted", name="org.bluez.Error.NotPermitted")

    class WriteCharacteristic(ExportedObject):
        flags = ["encrypt-write"]

        def __init__(self, name, uuid):
            self.uuid = uuid
            super().__init__(f"{service_path}/{name}", characteristic, {
                "UUID": uuid, "Service": dbus.ObjectPath(service_path),
                "Flags": dbus.Array(self.flags, signature="s"),
            })

        @method(characteristic, in_signature="aya{sv}", sender_keyword="sender", byte_arrays=True)
        def WriteValue(self, value, options, sender):
            check_sender(sender, options)
            try:
                receive(self.uuid, options.get("device"), bytes(value))
            except (ValueError, KeyError, struct.error, zlib.error):
                raise dbus.DBusException("Invalid packet", name="org.bluez.Error.Failed")

    class TelemetryCharacteristic(WriteCharacteristic):
        flags = ["encrypt-write", "notify", "encrypt-notify"]

        @signal(properties, signature="sa{sv}as")
        def PropertiesChanged(self, interface, changed, invalidated):
            pass

        def send_request(self, packet):
            self.PropertiesChanged(characteristic, {"Value": dbus.ByteArray(packet)}, [])

        @method(characteristic, sender_keyword="sender")
        def StartNotify(self, sender):
            check_sender(sender)
            telemetry.send = self.send_request

        @method(characteristic, sender_keyword="sender")
        def StopNotify(self, sender):
            check_sender(sender)
            telemetry.send = None
            telemetry.request_time = None

    class Advertisement(ExportedObject):
        @method(advertisement)
        def Release(self):
            pass

    def advertise():
        advertising.RegisterAdvertisement(ad_path, {}, reply_handler=lambda: None,
                                          error_handler=lambda error: None)

    bus = None
    try:
        bus = dbus.SystemBus(private=True, mainloop=DBusGMainLoop())
        bluez = bus.get_name_owner("org.bluez")
        manager = dbus.Interface(bus.get_object(bluez, "/"), object_manager)
        for path, interfaces in manager.GetManagedObjects().items():
            powered = interfaces.get("org.bluez.Adapter1", {}).get("Powered")
            if powered and gatt_manager in interfaces and advertising_manager in interfaces:
                adapter = bus.get_object(bluez, path)
                break
        else:
            raise RuntimeError("No powered Bluetooth LE adapter with peripheral support")

        Application(bus, app_path)
        ExportedObject(service_path, "org.bluez.GattService1", {
            "UUID": SERVICE_UUID, "Primary": dbus.Boolean(True),
        })
        TelemetryCharacteristic("data", TELEMETRY_UUID)
        WriteCharacteristic("page", PAGE_CONTROL_UUID)
        WriteCharacteristic("media", MEDIA_UUID)
        Advertisement(ad_path, advertisement, {
            "Type": "peripheral", "ServiceUUIDs": dbus.Array([SERVICE_UUID], signature="s"),
        })
        advertising = dbus.Interface(adapter, advertising_manager)
        gatt = dbus.Interface(adapter, gatt_manager)
        gatt.RegisterApplication(app_path, {}, reply_handler=advertise, error_handler=lambda error: None)
        return bus
    except (dbus.DBusException, RuntimeError):
        if bus is not None:
            bus.close()
        return None
