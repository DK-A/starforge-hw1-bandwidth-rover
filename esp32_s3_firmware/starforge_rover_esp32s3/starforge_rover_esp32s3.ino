/*
 * STARFORGE HW-1 | ESP32-S3 Motor Controller, Hardware Watchdog & Live Pin Telemetry
 * ----------------------------------------------------------------------------------
 * Receives compact differential-drive commands from Raspberry Pi over USB-Serial:
 *   Format: "M,<left_pwm>,<right_pwm>\n"  where pwm is in [-255, 255]
 *   E-Stop: "S\n"
 *   Ping:   "PING\n"
 *
 * Emits compact live status back to Raspberry Pi (~5 Hz + immediate on Stop/Failsafe):
 *   Format: "STAT,<left_cmd>,<right_cmd>,<failsafe>,<L_RPWM>,<L_LPWM>,<R_RPWM>,<R_LPWM>\n"
 *
 * Safety Feature (HW-1 Requirement):
 *   If no valid command/heartbeat is received within WATCHDOG_TIMEOUT_MS (450 ms),
 *   all 4 motors are immediately stopped (all PWM outputs = 0).
 */

#include <Arduino.h>
#include <cstring>
#include <cstdlib>

// --- Pin Definitions (Dual IBT-2 / BTS7960 Motor Drivers) ---
constexpr int L_RPWM = 4;
constexpr int L_LPWM = 5;
constexpr int L_REN  = 6;
constexpr int L_LEN  = 9;

constexpr int R_RPWM = 7;
constexpr int R_LPWM = 15;
constexpr int R_REN  = 16;
constexpr int R_LEN  = 10;

// Fixed based on live hardware test: both false -> W=FWD, S=REV, A=LEFT, D=RIGHT
constexpr bool INVERT_LEFT_MOTOR  = false;
constexpr bool INVERT_RIGHT_MOTOR = false;

constexpr int PIN_STATUS_LED = 2;

// --- PWM & Watchdog Configuration ---
constexpr int PWM_FREQ = 20000;       // 20 kHz (quiet, no motor whine)
constexpr int PWM_RES  = 8;           // 8-bit: 0 - 255
constexpr unsigned long WATCHDOG_TIMEOUT_MS = 450;
constexpr unsigned long STAT_INTERVAL_MS = 200; // 5 Hz live feedback

unsigned long lastCommandMs = 0;
unsigned long lastStatMs = 0;
bool failsafeActive = true;

int curLeftCmd = 0;
int curRightCmd = 0;
int curLRpwm = 0, curLLpwm = 0;
int curRRpwm = 0, curRLpwm = 0;

char inputBuffer[64];
size_t inputLen = 0;

void sendStatus() {
  Serial.print("STAT,");
  Serial.print(curLeftCmd);
  Serial.print(',');
  Serial.print(curRightCmd);
  Serial.print(',');
  Serial.print(failsafeActive ? 1 : 0);
  Serial.print(',');
  Serial.print(curLRpwm);
  Serial.print(',');
  Serial.print(curLLpwm);
  Serial.print(',');
  Serial.print(curRRpwm);
  Serial.print(',');
  Serial.println(curRLpwm);
}

void setMotorSide(int rpwmPin, int lpwmPin, int speed, bool invert, int& outR, int& outL) {
  speed = constrain(speed, -255, 255);
  if (invert) {
    speed = -speed;
  }

  if (speed > 0) {
    outR = speed;
    outL = 0;
  } else if (speed < 0) {
    outR = 0;
    outL = -speed;
  } else {
    outR = 0;
    outL = 0;
  }
  ledcWrite(rpwmPin, outR);
  ledcWrite(lpwmPin, outL);
}

void stopAllMotors() {
  curLeftCmd = 0;
  curRightCmd = 0;
  setMotorSide(L_RPWM, L_LPWM, 0, false, curLRpwm, curLLpwm);
  setMotorSide(R_RPWM, R_LPWM, 0, false, curRRpwm, curRLpwm);
}

void processCommand(const char* cmd) {
  if (cmd[0] == 'S' && (cmd[1] == '\0' || cmd[1] == '\r' || cmd[1] == '\n')) {
    stopAllMotors();
    failsafeActive = true;
    digitalWrite(PIN_STATUS_LED, LOW);
    Serial.println("ACK,STOP");
    sendStatus();
    return;
  }

  if (cmd[0] == 'M' && cmd[1] == ',') {
    char* endPtr = nullptr;
    long leftPwm = strtol(cmd + 2, &endPtr, 10);
    if (endPtr && *endPtr == ',') {
      long rightPwm = strtol(endPtr + 1, nullptr, 10);
      curLeftCmd = constrain(static_cast<int>(leftPwm), -255, 255);
      curRightCmd = constrain(static_cast<int>(rightPwm), -255, 255);
      setMotorSide(L_RPWM, L_LPWM, curLeftCmd, INVERT_LEFT_MOTOR, curLRpwm, curLLpwm);
      setMotorSide(R_RPWM, R_LPWM, curRightCmd, INVERT_RIGHT_MOTOR, curRRpwm, curRLpwm);
      lastCommandMs = millis();
      failsafeActive = false;
      digitalWrite(PIN_STATUS_LED, HIGH);
      return;
    }
  }

  if (strncmp(cmd, "PING", 4) == 0) {
    lastCommandMs = millis();
    Serial.println("PONG");
  }
}

void setup() {
  Serial.begin(115200);

  pinMode(L_REN, OUTPUT);
  pinMode(L_LEN, OUTPUT);
  pinMode(R_REN, OUTPUT);
  pinMode(R_LEN, OUTPUT);
  pinMode(PIN_STATUS_LED, OUTPUT);

  digitalWrite(L_REN, HIGH);
  digitalWrite(L_LEN, HIGH);
  digitalWrite(R_REN, HIGH);
  digitalWrite(R_LEN, HIGH);

  ledcAttach(L_RPWM, PWM_FREQ, PWM_RES);
  ledcAttach(L_LPWM, PWM_FREQ, PWM_RES);
  ledcAttach(R_RPWM, PWM_FREQ, PWM_RES);
  ledcAttach(R_LPWM, PWM_FREQ, PWM_RES);

  stopAllMotors();
  lastCommandMs = millis();
  lastStatMs = millis();
  Serial.println("STARFORGE_ESP32S3_READY");
  sendStatus();
}

void loop() {
  while (Serial.available() > 0) {
    char c = static_cast<char>(Serial.read());
    if (c == '\n' || c == '\r') {
      if (inputLen > 0) {
        inputBuffer[inputLen] = '\0';
        processCommand(inputBuffer);
        inputLen = 0;
      }
    } else if (inputLen < sizeof(inputBuffer) - 1) {
      inputBuffer[inputLen++] = c;
    }
  }

  unsigned long now = millis();

  // Hardware Watchdog: Safe-stop if link/Pi heartbeat drops
  if (!failsafeActive && (now - lastCommandMs > WATCHDOG_TIMEOUT_MS)) {
    stopAllMotors();
    failsafeActive = true;
    digitalWrite(PIN_STATUS_LED, LOW);
    Serial.println("WARN,FAILSAFE_STOP");
    sendStatus();
  }

  // Periodic live pin telemetry back to Raspberry Pi
  if (now - lastStatMs >= STAT_INTERVAL_MS) {
    lastStatMs = now;
    sendStatus();
  }
}
