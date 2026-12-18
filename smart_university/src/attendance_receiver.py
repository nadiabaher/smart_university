"""Receives attendance results from the face-recognition laptop.

The camera script runs on a different computer, so it cannot use a USB
serial port. Instead it sends the SAME JSON message (see docs/PROTOCOL.md)
as an HTTP POST over the local network. This file listens for it inside the
dashboard process and hands it to the same MessageHandler the boards use,
so it gets the same validation, state update and CSV history.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
from src.message_handler import MessageHandler

MAX_BODY_BYTES = 10_000  # an attendance message is tiny; refuse anything big


def start(port=None, handler=None):
    """Start the listener in a background thread. Returns the server, or
    None if the port is already in use (the dashboard keeps working)."""
    port = port or config.ATTENDANCE_PORT
    message_handler = handler if handler is not None else MessageHandler()

    class AttendanceRequest(BaseHTTPRequestHandler):
        def _reply(self, code, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            # Open http://<this-laptop-ip>:PORT/ in a browser to check it is reachable
            self._reply(200, {"status": "attendance receiver is running"})

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", 0))
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BODY_BYTES:
                self._reply(400, {"success": False, "error": "Bad message size"})
                return
            try:
                line = self.rfile.read(length).decode("utf-8")
            except UnicodeDecodeError:
                self._reply(400, {"success": False, "error": "Message is not text"})
                return

            # Check the module BEFORE handing the message over, so a message
            # for another module is refused and never reaches state or the CSV.
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                message = None
            if isinstance(message, dict) and message.get("module") not in (None, "attendance"):
                result = {"success": False,
                          "error": "This address only accepts attendance messages"}
            else:
                result = message_handler.handle_line(line)
            if not result["success"]:
                print(f"attendance message error: {result['error']}")
            self._reply(200 if result["success"] else 400, result)

        def log_message(self, format, *args):
            pass  # keep the terminal clean

    try:
        server = ThreadingHTTPServer(("0.0.0.0", port), AttendanceRequest)
    except OSError as error:
        print(f"Attendance receiver could not start on port {port}: {error}")
        return None

    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Attendance receiver listening on port {port}")
    return server