"""The exact JSON lines printed by firmware/parking/parking.ino and
firmware/door/door_controller.ino must be accepted by the message handler."""
from src.adapters import adapt_classroom_data, adapt_parking_data
from src.data_logger import DataLogger
from src.message_handler import MessageHandler
from src.state import SystemState

PARKING_STATUS = ('{"module":"parking","message_type":"sensor_update","data":{"available_spaces":1,'
                  '"occupied_spaces":1,"spaces":[{"space_id":"P1","status":"occupied"},'
                  '{"space_id":"P2","status":"available"}],'
                  '"gate_open":false,"entry_ir":false,"exit_ir":true}}')
PARKING_ENTRY = ('{"module":"parking","message_type":"sensor_update","data":{"event":"entry","event_id":1,'
                 '"uid":"65 2B 3A 03","duration_s":null,"fee":null,"reason":null}}')
PARKING_EXIT = ('{"module":"parking","message_type":"sensor_update","data":{"event":"exit","event_id":2,'
                '"uid":"65 2B 3A 03","duration_s":125,"fee":3,"reason":null}}')
PARKING_DENIED = ('{"module":"parking","message_type":"sensor_update","data":{"event":"denied","event_id":3,'
                  '"uid":"99 11 00 3C","duration_s":null,"fee":null,"reason":"unknown_card"}}')
DOOR_OPEN = ('{"module":"classroom","message_type":"sensor_update","data":{"distance_cm":34.5,'
             '"person_near":true,"rfid_valid":null,"fingerprint_valid":null,"face_recognized":null,'
             '"access_granted":true,"door_state":"open","door_open_count":4,"door_fault":false}}')
DOOR_NO_READING = ('{"module":"classroom","message_type":"sensor_update","data":{"distance_cm":null,'
                   '"person_near":false,"rfid_valid":null,"fingerprint_valid":null,"face_recognized":null,'
                   '"access_granted":null,"door_state":"closed","door_open_count":0,"door_fault":false}}')


def make(tmp_path):
    state = SystemState()
    return state, MessageHandler(state, DataLogger(str(tmp_path)))


def test_all_firmware_lines_are_accepted(tmp_path):
    _, handler = make(tmp_path)
    for line in (PARKING_STATUS, PARKING_ENTRY, PARKING_EXIT, PARKING_DENIED,
                 DOOR_OPEN, DOOR_NO_READING):
        result = handler.handle_line(line)
        assert result["success"], (line, result)


def test_parking_status_reaches_dashboard_format(tmp_path):
    state, handler = make(tmp_path)
    handler.handle_line(PARKING_STATUS)
    parking = adapt_parking_data(state.get_module("parking"))
    assert parking["available_spaces"] == 1 and parking["total_spaces"] == 2
    assert parking["gate_open"] is False and parking["exit_ir"] is True
    assert [s["status"] for s in parking["spaces"]] == ["occupied", "available"]


def test_exit_event_shows_duration_and_fee(tmp_path):
    state, handler = make(tmp_path)
    handler.handle_line(PARKING_STATUS)
    handler.handle_line(PARKING_ENTRY)
    handler.handle_line(PARKING_EXIT)
    parking = adapt_parking_data(state.get_module("parking"))
    assert parking["event"] == "exit" and parking["duration_s"] == 125 and parking["fee"] == 3
    assert parking["available_spaces"] == 1           # slot data survives the event message
    handler.handle_line(PARKING_DENIED)
    parking = adapt_parking_data(state.get_module("parking"))
    assert parking["event"] == "denied" and parking["fee"] is None   # no stale fee


def test_door_fields_reach_dashboard_format(tmp_path):
    state, handler = make(tmp_path)
    handler.handle_line(DOOR_OPEN)
    door = adapt_classroom_data(state.get_module("classroom"))
    assert door["access_granted"] is True and door["door_state"] == "open"
    assert door["door_open_count"] == 4 and door["door_fault"] is False
    handler.handle_line(DOOR_NO_READING)
    door = adapt_classroom_data(state.get_module("classroom"))
    assert door["distance_cm"] is None and door["access_status"] == "Waiting for verification"


def test_boot_garbage_is_rejected_not_crashing(tmp_path):
    _, handler = make(tmp_path)
    assert not handler.handle_line("ets Jun  8 2016 00:22:57")["success"]
    assert not handler.handle_line("UID: 65 2B 3A 03")["success"]
