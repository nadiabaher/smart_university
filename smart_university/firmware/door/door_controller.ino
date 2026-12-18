#include <ESP32Servo.h>

// ---------------- Pins ----------------
const int PIN_TRIG  = 13;   // HC-SR04 TRIG
const int PIN_ECHO  = 34;   // HC-SR04 ECHO
const int PIN_SERVO = 25;   // SG90 signal
const int PIN_REED  = 32;   // reed switch -> GPIO32 and GND

// ---------------- Settings (tune on the real model) ----------------
const float PERSON_NEAR_CM = 50.0;          // person detected within this distance
const int   SERVO_CLOSED   = 0;             // degrees
const int   SERVO_OPEN     = 90;            // degrees
const unsigned long DWELL_MS        = 400;  // person must stay near this long (ignores passersby)
const unsigned long CLOSE_DELAY_MS  = 4000; // [DASHBOARD] was 3000. Scenario: close 4 s after nobody is near
const unsigned long COOLDOWN_MS     = 1500; // wait after closing before reopening
const unsigned long CONFIRM_MS      = 3000; // reed switch must confirm the door within this time
const unsigned long SAMPLE_EVERY_MS = 60;
const unsigned long SEND_EVERY_MS   = 500;
const bool REED_LOW_MEANS_OPEN    = false;   // flip if open/closed is reversed
const bool SIM_REED_FOLLOWS_SERVO = false;  // Wokwi: true. Real hardware: false
const bool DEBUG_TEXT = false;               // true = readable text, false = JSON for the dashboard
const bool SEND_EXTRA = true;               // [DASHBOARD] was false. The dashboard shows open count + fault


// ---------------- State ----------------
Servo doorServo;
enum DoorCmd { CMD_CLOSED, CMD_OPEN };
DoorCmd cmd = CMD_CLOSED;
unsigned long nearSince = 0, lastNearAt = 0, cmdAt = 0, closedAt = 0;
unsigned long lastSample = 0, lastSend = 0, openCount = 0;
bool fault = false;

const int N = 5;
float samples[N] = {-1, -1, -1, -1, -1};
int sampleIdx = 0;
float distanceCm = -1;

// ---------------- Distance (raw + median filter) ----------------
float readDistanceOnce() {
  digitalWrite(PIN_TRIG, LOW);  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH); delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  unsigned long us = pulseIn(PIN_ECHO, HIGH, 30000UL);
  if (us == 0) return -1;
  return us * 0.0343f / 2.0f;
}

float medianDistance() {
  float v[N]; int n = 0;
  for (int i = 0; i < N; i++) if (samples[i] >= 0) v[n++] = samples[i];
  if (n < 3) return -1;
  for (int i = 1; i < n; i++) {
    float k = v[i]; int j = i - 1;
    while (j >= 0 && v[j] > k) { v[j + 1] = v[j]; j--; }
    v[j + 1] = k;
  }
  return v[n / 2];
}

// ---------------- Reed switch ----------------
bool reedOpen() {
  if (SIM_REED_FOLLOWS_SERVO) return cmd == CMD_OPEN;
  bool isLow = (digitalRead(PIN_REED) == LOW);
  return REED_LOW_MEANS_OPEN ? isLow : !isLow;
}

// ---------------- Output ----------------
void sendMessage(bool personNear) {
  const char* door = reedOpen() ? "open" : "closed";
  if (DEBUG_TEXT) {
    Serial.printf("dist=%.1f near=%d cmd=%s reed=%s fault=%d opens=%lu\n",
                  distanceCm, personNear, cmd == CMD_OPEN ? "OPEN" : "CLOSED", door, fault, openCount);
    return;
  }
  Serial.print("{\"module\":\"classroom\",\"message_type\":\"sensor_update\",\"data\":{");
  Serial.print("\"distance_cm\":");
  if (distanceCm >= 0) Serial.print(distanceCm, 1); else Serial.print("null");
  Serial.print(",\"person_near\":"); Serial.print(personNear ? "true" : "false");
  Serial.print(",\"rfid_valid\":null,\"fingerprint_valid\":null,\"face_recognized\":null");
  Serial.print(",\"access_granted\":"); Serial.print(cmd == CMD_OPEN ? "true" : "null");
  Serial.print(",\"door_state\":\""); Serial.print(door); Serial.print("\"");
  if (SEND_EXTRA) {
    Serial.print(",\"door_open_count\":"); Serial.print(openCount);
    Serial.print(",\"door_fault\":"); Serial.print(fault ? "true" : "false");
  }
  Serial.println("}}");
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_REED, INPUT_PULLUP);
  doorServo.setPeriodHertz(50);
  doorServo.attach(PIN_SERVO, 500, 2400);
  doorServo.write(SERVO_CLOSED);
  if (DEBUG_TEXT) Serial.println("door code v3 (no face ID) running");
}

void loop() {
  unsigned long now = millis();

  // 1) Acquire + filter
  if (now - lastSample >= SAMPLE_EVERY_MS) {
    lastSample = now;
    samples[sampleIdx] = readDistanceOnce();
    sampleIdx = (sampleIdx + 1) % N;
    distanceCm = medianDistance();
  }
  bool personNear = distanceCm >= 0 && distanceCm <= PERSON_NEAR_CM;
  if (personNear) { lastNearAt = now; if (nearSince == 0) nearSince = now; }
  else nearSince = 0;

  // 2) Decide
  if (cmd == CMD_CLOSED) {
    if (nearSince != 0 && now - nearSince >= DWELL_MS && now - closedAt >= COOLDOWN_MS) {
      doorServo.write(SERVO_OPEN);
      cmd = CMD_OPEN; cmdAt = now; openCount++;
    }
    fault = (now - cmdAt > CONFIRM_MS) && reedOpen();     // should be closed but reed says open
  } else {
    if (now - lastNearAt >= CLOSE_DELAY_MS) {
      doorServo.write(SERVO_CLOSED);
      cmd = CMD_CLOSED; cmdAt = now; closedAt = now;
    }
    fault = (now - cmdAt > CONFIRM_MS) && !reedOpen();    // commanded open but reed says closed
  }

  // 3) Report
  if (now - lastSend >= SEND_EVERY_MS) { lastSend = now; sendMessage(personNear); }
}
