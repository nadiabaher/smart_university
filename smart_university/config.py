"""All settings in one place."""

# Keep False until the boards are connected
HARDWARE_MODE = False

# Change these COM ports when you connect the boards
# (Windows: Device Manager -> Ports (COM & LPT))
PARKING_PORT = "COM5"      # Arduino Uno (garage)
CLASSROOM_PORT = "COM6"    # ESP32 (door)

# Serial speed of each board. Must match Serial.begin(...) in its .ino file
PARKING_BAUD = 115200
CLASSROOM_BAUD = 115200
BAUD_RATE = 115200         # default used when a board has no setting

# Port where the dashboard waits for attendance results from the
# face-recognition laptop (sent over Wi-Fi, not USB)
ATTENDANCE_PORT = 8765

# A person is "near" the classroom door at or below this distance
PERSON_NEAR_CM = 50

# One entry per physical IR parking-slot sensor
PARKING_SPACES = ["P1", "P2"]
SESSION_ID = "LAB_01"
DATA_DIR = "data"

MODULES = ("parking", "attendance", "classroom")

# Fields that change on every reading. A message that differs only in these
# fields is NOT written to the CSV again (the dashboard still shows it live).
NOISY_FIELDS = ("distance_cm",)
