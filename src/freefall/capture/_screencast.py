"""System Python helper. Keep the portal connection alive for the PipeWire stream."""
import sys
import uuid

import dbus
import gi
from dbus.mainloop.glib import DBusGMainLoop

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst

SERVICE = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"


def share():
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    portal = dbus.Interface(bus.get_object(SERVICE, PATH), "org.freedesktop.portal.ScreenCast")

    def request(method, *args, **options):
        token = "ff" + uuid.uuid4().hex
        sender = bus.get_unique_name()[1:].replace(".", "_")
        loop = GLib.MainLoop()
        response = []

        def answered(code, result):
            response.append((code, result))
            loop.quit()

        match = bus.add_signal_receiver(answered, "Response", "org.freedesktop.portal.Request",
                                        SERVICE, f"{PATH}/request/{sender}/{token}")
        try:
            method(*args, dbus.Dictionary(dict(options, handle_token=token), signature="sv"))
            loop.run()
        finally:
            match.remove()
        code, result = response[0]
        if code:
            raise RuntimeError("Screen sharing cancelled or denied")
        return result

    session = dbus.ObjectPath(request(portal.CreateSession, session_handle_token="ff" + uuid.uuid4().hex)["session_handle"])
    request(portal.SelectSources, session, types=dbus.UInt32(1), multiple=dbus.Boolean(False))
    node, _ = request(portal.Start, session, "")["streams"][0]
    fd = portal.OpenPipeWireRemote(session, dbus.Dictionary(signature="sv")).take()
    return bus, f"pipewiresrc fd={int(fd)} path={int(node)}"


def stream(source):
    Gst.init(None)
    pipe = Gst.parse_launch(source + " ! videoconvert ! jpegenc quality=95 ! appsink name=out max-buffers=1 drop=true sync=false")
    sink = pipe.get_by_name("out")
    pull_signal = "try-pull-sample"
    pipe.set_state(Gst.State.PLAYING)
    try:
        for line in sys.stdin.buffer:
            sample = sink.emit(pull_signal, 5 * Gst.SECOND)
            if not sample:
                raise RuntimeError("No PipeWire frame, check screen sharing")
            buf = sample.get_buffer()
            data = buf.extract_dup(0, buf.get_size())
            sys.stdout.buffer.write(len(data).to_bytes(4, "big") + data)
            sys.stdout.buffer.flush()
    finally:
        pipe.set_state(Gst.State.NULL)


if __name__ == "__main__":
    try:
        bus, source = share()
        stream(source)
    except Exception as exc:
        sys.exit(str(exc))
