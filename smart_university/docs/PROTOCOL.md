# JSON Protocol

Every board (and the face recognition code) sends **one JSON object per line**
(115200 baud, each message ends with a newline). The serial port carries
**only** JSON lines: no debug text. Invalid lines are rejected and printed in
the terminal; nothing is saved.

```
{"module": "...", "message_type": "...", "data": { ... }}
```

| module     | message_type        | sent by                          | board / baud          |
|------------|---------------------|----------------------------------|-----------------------|
| parking    | `sensor_update`     | Arduino Uno (garage)             | `PARKING_BAUD` 115200 |
| classroom  | `sensor_update`     | ESP32 (door)                     | `CLASSROOM_BAUD` 115200 |
| attendance | `attendance_update` | laptop (face recognition)        | no serial             |

You may send only the fields that changed; the dashboard merges them.
Extra fields are allowed (they are saved and passed through).
The baud rate in the `.ino` (`Serial.begin`) must match `config.py`.

## parking: status line (sent every ~1 s and when the gate moves)
```json
{"module":"parking","message_type":"sensor_update","data":{
 "available_spaces":1,"occupied_spaces":1,
 "spaces":[{"space_id":"P1","status":"occupied"},{"space_id":"P2","status":"available"}],
 "gate_open":false,"entry_ir":false,"exit_ir":true}}
```
- Counts are non-negative integers and `available + occupied` must equal the length of `spaces`.
- One IR sensor per slot. `status` is `occupied` or `available`.
- `gate_open`, `entry_ir`, `exit_ir` are booleans.

## parking: event line (sent once per RFID scan)
```json
{"module":"parking","message_type":"sensor_update","data":{
 "event":"exit","event_id":2,"uid":"65 2B 3A 03","duration_s":125,"fee":3,"reason":null}}
```
- `event`: `entry`, `exit` or `denied`. `event_id` counts up from 1 after each boot.
- `duration_s` and `fee` (EGP) are only filled for `exit`; `reason` only for `denied`
  (`unknown_card`, `already_inside`, `no_entry_record`). Always send all fields (use `null`)
  so old values never stay on the dashboard.

## classroom (door)
```json
{"module":"classroom","message_type":"sensor_update","data":{
 "distance_cm":34.5,"person_near":true,"rfid_valid":null,"fingerprint_valid":null,
 "face_recognized":null,"access_granted":true,"door_state":"open",
 "door_open_count":4,"door_fault":false}}
```
- `distance_cm`: number >= 0, or `null` when the ultrasonic sensor has no echo.
- `door_state` comes from the **reed switch**: `"open"` or `"closed"`.
- `access_granted`: `true` while the servo holds the door open, otherwise `null`.
- `door_fault`: `true` when the servo command and the reed switch disagree for more than 3 s.
- Booleans may be `true`, `false` or `null` (= not checked).

## attendance
```json
{"module":"attendance","message_type":"attendance_update","data":{
 "student_id":"2024001","student_name":"Ahmed","recognized":true,
 "attendance_recorded":true,"timestamp":"2026-11-18 10:30:00","session_id":"LAB_01"}}
```
- `attendance_recorded: true` requires `recognized: true`, a `student_id` and a `student_name`.
- Unknown face: `recognized: false`, `attendance_recorded: false`.

## What is saved to CSV
Every valid message updates the dashboard. A row is added to `data/<module>_history.csv`
only when something changed (a changing `distance_cm` alone does not add rows).
Every attendance message is always saved.
