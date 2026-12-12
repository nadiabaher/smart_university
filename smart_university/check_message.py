"""Paste a JSON line from your ESP32 / camera code to check it matches docs/PROTOCOL.md.

Run:  python check_message.py
Nothing is saved and the dashboard is not affected.
"""
from src.message_handler import MessageHandler
from src.state import SystemState

handler = MessageHandler(state=SystemState())

print("Paste one JSON message per line (empty line to quit).")
while True:
    line = input("> ").strip()
    if not line:
        break
    result = handler.handle_line(line, log=False)
    print("OK - valid message" if result["success"] else f"REJECTED: {result['error']}")
