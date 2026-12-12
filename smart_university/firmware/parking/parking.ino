// ============================================================================
// SMART PARKING - Arduino Uno (USB serial -> laptop -> Streamlit dashboard)
//
// This is the garage teammate's code with INTEGRATION CHANGES marked
// "// [DASHBOARD]". The garage logic (entry, exit, fees, gate, LCD) is unchanged.
// Changes:
//   1. Serial speed is 115200 (a status line is ~300 characters; 9600 baud
//      would freeze the loop for ~0.3 s every report).
//   2. Plain-text prints ("UID: ...") removed. The serial port now carries
//      ONLY JSON lines, in the format described in docs/PROTOCOL.md.
//   3. sendStatus() reports slot occupancy + gate every second.
//   4. sendEvent() reports each entry / exit / denied card.
// ============================================================================
#include <SPI.h>
#include <MFRC522.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <Servo.h>

// ---------------- PINS ----------------
#define ENTRY_IR   2
#define EXIT_IR    3
#define SLOT1_IR   5
#define SERVO_PIN  6
#define SLOT2_IR   7
#define RST_PIN    9
#define SS_PIN     10

// ---------------- SETTINGS ----------------
#define LCD_ADDR        0x27     // try 0x3F if the LCD stays blank
#define TOTAL_SLOTS     2
#define GATE_CLOSED     0        // servo angles
#define GATE_OPEN       90
#define SCAN_TIMEOUT    15000UL  // ms to wait for a card
#define PASS_DELAY      2500UL   // ms to keep gate open after car clears sensor
#define COOLDOWN        3000UL   // ms to ignore sensors after a gate cycle
#define FEE_PER_MINUTE  1        // fee units per started minute
#define CURRENCY        "EGP"
#define SERIAL_BAUD     115200   // [DASHBOARD] must match PARKING_BAUD in config.py
#define REPORT_EVERY    1000UL   // [DASHBOARD] ms between status lines

// IR obstacle sensors output LOW when something is detected
#define DETECTED LOW

// ---------------- AUTHORIZED CARDS ----------------
#define NUM_CARDS 2
byte authUID[NUM_CARDS][4] = {
  {0x65, 0x2B, 0x3A, 0x03},  //Card 1
  {0x13, 0xAA, 0xFF, 0x06}   // Card 2
};
bool inside[NUM_CARDS]             = {false,false};
unsigned long entryTime[NUM_CARDS] = {0,0};

// ---------------- OBJECTS ----------------
MFRC522 rfid(SS_PIN, RST_PIN);
LiquidCrystal_I2C lcd(LCD_ADDR, 16, 2);
Servo gate;

const uint8_t slotPins[TOTAL_SLOTS] = {SLOT1_IR, SLOT2_IR};
unsigned long lastGateEvent = 0;
int lastShownFree = -1;

// [DASHBOARD] reporting state
bool gateIsOpen = false;
unsigned long lastReport = 0;
unsigned long eventId = 0;

// ---------------- HELPERS ----------------
void show(const char *l1, const char *l2 = "") {
  char buf[17];
  lcd.setCursor(0, 0);
  snprintf(buf, sizeof(buf), "%-16s", l1);
  lcd.print(buf);
  lcd.setCursor(0, 1);
  snprintf(buf, sizeof(buf), "%-16s", l2);
  lcd.print(buf);
}

bool detected(uint8_t pin) {
  return digitalRead(pin) == DETECTED;
}

int freeSlots() {
  int occupied = 0;
  for (uint8_t i = 0; i < TOTAL_SLOTS; i++) {
    if (detected(slotPins[i])) occupied++;
  }
  return TOTAL_SLOTS - occupied;
}

// ---------------- [DASHBOARD] JSON OUTPUT ----------------
// Status line: slot occupancy, gate and entry/exit sensors.
void sendStatus() {
  bool occ[TOTAL_SLOTS];          // read every sensor ONCE so the counts always match the list
  int occupied = 0;
  for (uint8_t i = 0; i < TOTAL_SLOTS; i++) {
    occ[i] = detected(slotPins[i]);
    if (occ[i]) occupied++;
  }

  Serial.print(F("{\"module\":\"parking\",\"message_type\":\"sensor_update\",\"data\":{"));
  Serial.print(F("\"available_spaces\":")); Serial.print(TOTAL_SLOTS - occupied);
  Serial.print(F(",\"occupied_spaces\":")); Serial.print(occupied);
  Serial.print(F(",\"spaces\":["));
  for (uint8_t i = 0; i < TOTAL_SLOTS; i++) {
    if (i > 0) Serial.print(',');
    Serial.print(F("{\"space_id\":\"P")); Serial.print(i + 1);
    Serial.print(F("\",\"status\":\""));
    if (occ[i]) Serial.print(F("occupied")); else Serial.print(F("available"));
    Serial.print(F("\"}"));
  }
  Serial.print(F("],\"gate_open\":")); Serial.print(gateIsOpen ? F("true") : F("false"));
  Serial.print(F(",\"entry_ir\":"));   Serial.print(detected(ENTRY_IR) ? F("true") : F("false"));
  Serial.print(F(",\"exit_ir\":"));    Serial.print(detected(EXIT_IR) ? F("true") : F("false"));
  Serial.println(F("}}"));
  lastReport = millis();
}

void reportIfDue() {
  if (millis() - lastReport >= REPORT_EVERY) sendStatus();
}

// Prints a card UID the way the dashboard shows it: "65 2B 3A 03"
void printUid(const byte *uid) {
  for (byte i = 0; i < 4; i++) {
    if (i > 0) Serial.print(' ');
    if (uid[i] < 0x10) Serial.print('0');
    Serial.print(uid[i], HEX);
  }
}

// Event line: type = "entry" | "exit" | "denied".
// durationS / fee = -1 when not applicable. reason = NULL when not applicable.
// Every field is always sent so old values never linger on the dashboard.
void sendEvent(const __FlashStringHelper *type, const byte *uid,
               long durationS, long fee, const __FlashStringHelper *reason) {
  eventId++;
  Serial.print(F("{\"module\":\"parking\",\"message_type\":\"sensor_update\",\"data\":{"));
  Serial.print(F("\"event\":\""));   Serial.print(type);
  Serial.print(F("\",\"event_id\":")); Serial.print(eventId);
  Serial.print(F(",\"uid\":\""));    printUid(uid); Serial.print('"');
  Serial.print(F(",\"duration_s\":"));
  if (durationS >= 0) Serial.print(durationS); else Serial.print(F("null"));
  Serial.print(F(",\"fee\":"));
  if (fee >= 0) Serial.print(fee); else Serial.print(F("null"));
  Serial.print(F(",\"reason\":"));
  if (reason) { Serial.print('"'); Serial.print(reason); Serial.print('"'); }
  else Serial.print(F("null"));
  Serial.println(F("}}"));
}

void showIdle(bool force = false) {
  int f = freeSlots();
  if (!force && f == lastShownFree) return;
  lastShownFree = f;
  char l2[17];
  if (f == 0) snprintf(l2, sizeof(l2), "Parking Full");
  else snprintf(l2, sizeof(l2), "Free slots: %d/%d", f, TOTAL_SLOTS);
  show("Smart Parking", l2);
}

// Returns true and fills uid[4] if a card was read
bool readCard(byte *uid) {
  if (!rfid.PICC_IsNewCardPresent()) return false;
  if (!rfid.PICC_ReadCardSerial()) return false;

  for (byte i = 0; i < 4; i++) uid[i] = rfid.uid.uidByte[i];

  // [DASHBOARD] the old "UID: ..." text print was removed (it is sent in the event line instead)

  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();
  return true;
}

int findCard(const byte *uid) {
  for (int i = 0; i < NUM_CARDS; i++) {
    if (memcmp(uid, authUID[i], 4) == 0) return i;
  }
  return -1;
}

// Wait for a card while the car is still at the sensor
bool scanCard(uint8_t irPin, byte *uid) {
  unsigned long start = millis();
  while (millis() - start < SCAN_TIMEOUT && detected(irPin)) {
    if (readCard(uid)) return true;
    delay(50);
    reportIfDue();                    // [DASHBOARD] keep reporting while waiting
  }
  return false;
}

void openGateAndWait(uint8_t irPin) {
  gate.write(GATE_OPEN);
  gateIsOpen = true;                  // [DASHBOARD]
  sendStatus();                       // [DASHBOARD] tell the dashboard right away
  unsigned long start = millis();
  // wait for the car to move past the sensor (max 10 s)
  while (detected(irPin) && millis() - start < 10000UL) { delay(50); reportIfDue(); }
  unsigned long passStart = millis();
  while (millis() - passStart < PASS_DELAY) { delay(50); reportIfDue(); }   // was delay(PASS_DELAY)
  gate.write(GATE_CLOSED);
  gateIsOpen = false;                 // [DASHBOARD]
  sendStatus();                       // [DASHBOARD]
  lastGateEvent = millis();
  delay(600);
  lastShownFree = -1;
}

// ---------------- ENTRY ----------------
void handleEntry() {
  if (freeSlots() == 0) {
    show("Parking Full", "Please wait...");
    while (detected(ENTRY_IR)) { delay(100); reportIfDue(); }
    lastShownFree = -1;
    return;
  }

  show("Scan your card", "on the reader");
  byte uid[4];
  if (!scanCard(ENTRY_IR, uid)) {
    lastShownFree = -1;
    return;
  }

  int idx = findCard(uid);
  if (idx < 0) {
    show("Access Denied", "Unknown card");
    sendEvent(F("denied"), uid, -1, -1, F("unknown_card"));        // [DASHBOARD]
    delay(2000);
  } else if (inside[idx]) {
    show("Already inside", "Use exit gate");
    sendEvent(F("denied"), uid, -1, -1, F("already_inside"));      // [DASHBOARD]
    delay(2000);
  } else {
    inside[idx] = true;
    entryTime[idx] = millis();
    show("Welcome!", "Gate opening...");
    sendEvent(F("entry"), uid, -1, -1, NULL);                      // [DASHBOARD]
    openGateAndWait(ENTRY_IR);
    return;
  }
  lastShownFree = -1;
}

// ---------------- EXIT ----------------
void handleExit() {
  show("Scan your card", "to exit");
  byte uid[4];
  if (!scanCard(EXIT_IR, uid)) {
    lastShownFree = -1;
    return;
  }

  int idx = findCard(uid);
  if (idx < 0) {
    show("Access Denied", "Unknown card");
    sendEvent(F("denied"), uid, -1, -1, F("unknown_card"));        // [DASHBOARD]
    delay(2000);
  } else if (!inside[idx]) {
    show("No entry record", "See attendant");
    sendEvent(F("denied"), uid, -1, -1, F("no_entry_record"));     // [DASHBOARD]
    delay(2000);
  } else {
    unsigned long secs = (millis() - entryTime[idx]) / 1000UL;
    unsigned long mins = (secs + 59) / 60;          // round up
    unsigned long fee  = mins * FEE_PER_MINUTE;

    char l1[17], l2[17];
    snprintf(l1, sizeof(l1), "Time %02lu:%02lu:%02lu",
             secs / 3600, (secs / 60) % 60, secs % 60);
    snprintf(l2, sizeof(l2), "Fee: %lu %s", fee, CURRENCY);
    show(l1, l2);
    sendEvent(F("exit"), uid, (long)secs, (long)fee, NULL);        // [DASHBOARD]

    inside[idx] = false;
    entryTime[idx] = 0;
    delay(1500);
    show("Thank you!", "Safe driving");
    openGateAndWait(EXIT_IR);
    return;
  }
  lastShownFree = -1;
}

// ---------------- SETUP / LOOP ----------------
void setup() {
  Serial.begin(SERIAL_BAUD);          // [DASHBOARD] was 9600
  SPI.begin();
  rfid.PCD_Init();

  pinMode(ENTRY_IR, INPUT);
  pinMode(EXIT_IR, INPUT);
  for (uint8_t i = 0; i < TOTAL_SLOTS; i++) pinMode(slotPins[i], INPUT);

  gate.attach(SERVO_PIN);
  gate.write(GATE_CLOSED);

  lcd.init();
  lcd.backlight();
  show("Smart Parking", "Starting...");
  delay(1500);
  showIdle(true);
  sendStatus();                       // [DASHBOARD] first report right after boot
}

void loop() {
  showIdle();
  reportIfDue();                      // [DASHBOARD]

  if (millis() - lastGateEvent < COOLDOWN) return;

  if (detected(ENTRY_IR)) {
    handleEntry();
  } else if (detected(EXIT_IR)) {
    handleExit();
  }
}
