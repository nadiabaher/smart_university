# Smart University System

IoT project: smart parking, classroom access and face-recognition attendance.
ESP32 boards -> serial JSON -> Python -> Streamlit dashboard + CSV history.

## Run
```
pip install -r requirements.txt
streamlit run app.py        # dashboard (simulation mode by default)
pytest                      # tests
```

## Project layout
```
app.py                  dashboard (run this)
config.py               ports, COM numbers, thresholds, HARDWARE_MODE
src/
  message_handler.py    validates incoming JSON, updates state, logs to CSV
  state.py              latest readings shared by the whole app
  data_logger.py        CSV history in data/
  access_logic.py       the door-access rule
  adapters.py           formats data for the dashboard
  simulator.py          fake sensors for demos without hardware
  serial_manager.py     reads the ESP32 boards over USB
  face_recognition.py   <- attendance teammate pastes here
firmware/parking/       <- parking teammate pastes ESP32 code here
firmware/door/          <- classroom teammate pastes ESP32 code here
docs/PROTOCOL.md        exact JSON each teammate must send
tests/
```

## Connecting the real hardware
1. Upload `firmware/parking/parking.ino` to the Arduino Uno and `firmware/door/door_controller.ino` to the ESP32 (Arduino IDE).
2. Close the Arduino Serial Monitor (only one program can use a COM port).
3. Find each board's port: Device Manager -> Ports (COM & LPT).
4. In `config.py` set `PARKING_PORT`, `CLASSROOM_PORT` and `HARDWARE_MODE = True`.
5. `streamlit run app.py`. The sidebar shows each board as live, with the age of its last message.
   To upload new firmware later, stop the dashboard first (it holds the ports).

## Team guide

**Everyone: read `docs/PROTOCOL.md` first.** It is the contract between your code and the dashboard.

### Who owns what
| Person | Your files | Your job |
|---|---|---|
| Parking | `firmware/parking/parking.ino` | Arduino Uno: IR sensors, RFID, servo gate, LCD; prints `parking` JSON lines |
| Classroom access | `firmware/door/door_controller.ino` | ESP32: ultrasonic, reed switch, servo; prints `classroom` JSON lines |
| Face recognition | `src/face_recognition.py` (+ your own helper files in `src/`) | Laptop camera + OpenCV; send `attendance` messages when a student is recognized |
| Integrator (team lead) | everything else | `app.py`, `config.py`, `message_handler.py`, `state.py`, `adapters.py`, `data_logger.py`, `serial_manager.py`, `simulator.py`, `access_logic.py` |

Do not edit the integrator's files. If you need a new field or a change there, ask the integrator.
Add any new libraries (for example `opencv-python`) to `requirements.txt`.

### Check your messages without the dashboard
```
python check_message.py
```
Paste one JSON line (copy it from the Arduino Serial Monitor, or print it from Python). It answers `OK` or tells you what is wrong.

### Rules for the ESP32 code
- Serial speed is **115200**. End every message with a newline (`Serial.println`).
- The serial port may only carry JSON lines. Do not print debug text on it, or the Python side will reject those lines (use an LCD/LED for debugging, or remove prints before the demo).
- JSON uses lowercase `true`, `false`, `null` and double quotes.
- **Close the Arduino Serial Monitor before running the dashboard.** Only one program can use a COM port at a time.
- Send readings when something changes (and every second or two as a heartbeat), not hundreds of times per second.

### Face recognition notes
- Report a recognized student with `recognized: true`, `attendance_recorded: true`, `student_id`, `student_name`; an unknown face with both `false`.
- Aim for one function (for example `run_camera()`) that loops and sends messages. The integrator will start it from the dashboard.
- Student photos are personal data. Keep them out of the repo (add the folder to `.gitignore`) unless the team agrees otherwise.

### Git workflow
1. Clone the repo, create your own branch (`parking`, `classroom` or `attendance`).
2. Commit often, push your branch, and open a Pull Request into `main`. The integrator merges.
3. Before starting new work, switch to `main` and pull the latest version.
4. Run `pytest` before opening a Pull Request.
