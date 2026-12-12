/*
 * STARFORGE HW-1 | Standalone ESP32-S3 Wi-Fi Motor Driver Test Dashboard
 * ----------------------------------------------------------------------
 * No Pi 5, no USB data cable, no router needed!
 * 1. Flash to ESP32-S3 (Board: "ESP32S3 Dev Module")
 * 2. Connect phone/laptop to Wi-Fi:
 *      SSID: STARFORGE-ESP32
 *      PASS: starforge123
 * 3. Open browser: http://192.168.4.1
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>

// --- Wi-Fi AP Credentials ---
const char* AP_SSID = "STARFORGE-ESP32";
const char* AP_PASS = "starforge123";

// --- Pin Definitions (Dual IBT-2 / BTS7960 Motor Drivers) ---
constexpr int L_RPWM = 4;
constexpr int L_LPWM = 5;
constexpr int L_REN  = 6;
constexpr int L_LEN  = 9;

constexpr int R_RPWM = 7;
constexpr int R_LPWM = 15;
constexpr int R_REN  = 16;
constexpr int R_LEN  = 10;

constexpr bool INVERT_LEFT_MOTOR  = true;
constexpr bool INVERT_RIGHT_MOTOR = false;
constexpr int PIN_STATUS_LED = 2;

// --- PWM & Watchdog ---
constexpr int PWM_FREQ = 20000;
constexpr int PWM_RES  = 8;
constexpr unsigned long WATCHDOG_TIMEOUT_MS = 800;

WebServer server(80);

unsigned long lastCommandMs = 0;
bool failsafeActive = true;
int curLeftCmd = 0, curRightCmd = 0;
int curLRpwm = 0, curLLpwm = 0, curRRpwm = 0, curRLpwm = 0;
String lastEvent = "READY";

void setMotorSide(int rpwmPin, int lpwmPin, int speed, bool invert, int& outR, int& outL) {
  speed = constrain(speed, -255, 255);
  if (invert) speed = -speed;
  if (speed > 0) {
    outR = speed; outL = 0;
  } else if (speed < 0) {
    outR = 0; outL = -speed;
  } else {
    outR = 0; outL = 0;
  }
  ledcWrite(rpwmPin, outR);
  ledcWrite(lpwmPin, outL);
}

void stopAllMotors(const char* reason) {
  curLeftCmd = 0;
  curRightCmd = 0;
  setMotorSide(L_RPWM, L_LPWM, 0, false, curLRpwm, curLLpwm);
  setMotorSide(R_RPWM, R_LPWM, 0, false, curRRpwm, curRLpwm);
  failsafeActive = true;
  lastEvent = reason;
  digitalWrite(PIN_STATUS_LED, LOW);
}

const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html>
<head>
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>STARFORGE ESP32-S3 Wi-Fi Test</title>
  <style>
    body{margin:0;font-family:system-ui,sans-serif;background:#0d1117;color:#e6edf3;padding:14px}
    .box{max-width:460px;margin:auto;background:#161b22;border:1px solid #30363d;border-radius:12px;padding:14px}
    h2{margin:0 0 6px;font-size:18px}
    .st{font-weight:700;font-size:14px;margin-bottom:10px}
    .grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:10px 0}
    button{padding:14px 8px;border:1px solid #30363d;border-radius:8px;background:#21262d;color:#fff;font-weight:700;font-size:14px;user-select:none;touch-action:none}
    button:active{background:#388bfd}
    .red{background:#da3633;border-color:#f85149}
    .amb{background:#9e6a03;border-color:#d29922;width:100%;margin-top:8px}
    input[type=range]{width:100%;margin:4px 0 8px}
    label{display:flex;justify-content:space-between;font-size:13px;color:#8b949e}
    .pins{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:10px;text-align:center}
    .pin{background:#0d1117;border:1px solid #30363d;border-radius:6px;padding:6px;font-family:monospace;font-size:11px}
    .pin b{display:block;font-size:16px;color:#58a6ff;margin-top:2px}
  </style>
</head>
<body>
  <div class="box">
    <h2>ESP32-S3 Wi-Fi Driver Test</h2>
    <div id="st" class="st" style="color:#f85149">FAILSAFE | L:0 R:0 | READY</div>

    <label><span>Speed Limit (PWM)</span><b id="sv">100</b></label>
    <input id="spd" type="range" min="30" max="255" value="100" oninput="sv.textContent=this.value">

    <div class="grid">
      <div></div>
      <button onpointerdown="hold(1,1)" onpointerup="rel()" onpointercancel="rel()" onpointerleave="rel()">FWD (W)</button>
      <div></div>
      <button onpointerdown="hold(-1,1)" onpointerup="rel()" onpointercancel="rel()" onpointerleave="rel()">LEFT (A)</button>
      <button class="red" onclick="stopNow()">STOP</button>
      <button onpointerdown="hold(1,-1)" onpointerup="rel()" onpointercancel="rel()" onpointerleave="rel()">RIGHT (D)</button>
      <div></div>
      <button onpointerdown="hold(-1,-1)" onpointerup="rel()" onpointercancel="rel()" onpointerleave="rel()">REV (S)</button>
      <div></div>
    </div>

    <label><span>Left Driver (FL+RL)</span><b id="lv">0</b></label>
    <input id="sl" type="range" min="-255" max="255" value="0" oninput="sld()">
    <label><span>Right Driver (FR+RR)</span><b id="rv">0</b></label>
    <input id="sr" type="range" min="-255" max="255" value="0" oninput="sld()">

    <button class="red" style="width:100%" onclick="stopNow()">EMERGENCY STOP (SPACE)</button>
    <button class="amb" onclick="wdTest()">Test Watchdog (Pause 1s)</button>

    <div class="pins">
      <div class="pin">L_RPWM<b id="p1">0</b></div>
      <div class="pin">L_LPWM<b id="p2">0</b></div>
      <div class="pin">R_RPWM<b id="p3">0</b></div>
      <div class="pin">R_LPWM<b id="p4">0</b></div>
    </div>
  </div>
  <script>
    let L=0, R=0, active=false, paused=false;
    const keys=new Set();
    function sendDrive(l,r){
      L=l; R=r; active=(l!==0||r!==0);
      sl.value=l; lv.textContent=l; sr.value=r; rv.textContent=r;
      if(!paused) fetch(`/drive?l=${l}&r=${r}`).catch(()=>{});
    }
    function hold(ld,rd){ const s=+spd.value; sendDrive(ld*s, rd*s); }
    function rel(){ stopNow(); }
    function sld(){ sendDrive(+sl.value, +sr.value); }
    function stopNow(){ keys.clear(); L=0; R=0; active=false; sl.value=0; lv.textContent=0; sr.value=0; rv.textContent=0; fetch('/stop').catch(()=>{}); }
    function wdTest(){ paused=true; setTimeout(()=>{ paused=false; }, 1100); }

    setInterval(()=>{ if(active && !paused) fetch(`/drive?l=${L}&r=${R}`).catch(()=>{}); }, 150);
    setInterval(()=>{
      fetch('/stat').then(r=>r.json()).then(d=>{
        st.textContent = `${d.fs?'FAILSAFE':'ACTIVE'} | L:${d.l} R:${d.r} | ${d.ev}`;
        st.style.color = d.fs ? '#f85149' : '#3fb950';
        p1.textContent=d.lr; p2.textContent=d.ll; p3.textContent=d.rr; p4.textContent=d.rl;
      }).catch(()=>{});
    }, 250);

    addEventListener('keydown', e=>{
      if(e.code==='Space'){ e.preventDefault(); stopNow(); return; }
      const k=e.key.toLowerCase();
      if('wasd'.includes(k) && !keys.has(k)){ keys.add(k); updKeys(); }
    });
    addEventListener('keyup', e=>{
      const k=e.key.toLowerCase();
      if(keys.has(k)){ keys.delete(k); keys.size?updKeys():stopNow(); }
    });
    function updKeys(){
      const f=(keys.has('w')?1:0)-(keys.has('s')?1:0);
      const t=(keys.has('d')?1:0)-(keys.has('a')?1:0);
      const s=+spd.value;
      sendDrive(Math.max(-255,Math.min(255,(f+t)*s)), Math.max(-255,Math.min(255,(f-t)*s)));
    }
  </script>
</body>
</html>
)rawliteral";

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

  stopAllMotors("READY");

  WiFi.mode(WIFI_AP);
  WiFi.setSleep(false);
  WiFi.softAPConfig(IPAddress(192, 168, 4, 1), IPAddress(192, 168, 4, 1), IPAddress(255, 255, 255, 0));
  WiFi.softAP(AP_SSID, AP_PASS, 1, 0, 4);
  Serial.print("AP Started! SSID: "); Serial.println(AP_SSID);
  Serial.print("Open: http://"); Serial.println(WiFi.softAPIP());

  server.on("/", []() {
    server.send_P(200, "text/html", INDEX_HTML);
  });

  server.on("/drive", []() {
    curLeftCmd  = constrain(server.arg("l").toInt(), -255, 255);
    curRightCmd = constrain(server.arg("r").toInt(), -255, 255);
    setMotorSide(L_RPWM, L_LPWM, curLeftCmd, INVERT_LEFT_MOTOR, curLRpwm, curLLpwm);
    setMotorSide(R_RPWM, R_LPWM, curRightCmd, INVERT_RIGHT_MOTOR, curRRpwm, curRLpwm);
    lastCommandMs = millis();
    failsafeActive = false;
    lastEvent = "DRIVE";
    digitalWrite(PIN_STATUS_LED, HIGH);
    server.send(200, "text/plain", "OK");
  });

  server.on("/stop", []() {
    stopAllMotors("STOP");
    server.send(200, "text/plain", "STOPPED");
  });

  server.on("/stat", []() {
    String json = "{\"l\":" + String(curLeftCmd) +
                  ",\"r\":" + String(curRightCmd) +
                  ",\"fs\":" + String(failsafeActive ? 1 : 0) +
                  ",\"lr\":" + String(curLRpwm) +
                  ",\"ll\":" + String(curLLpwm) +
                  ",\"rr\":" + String(curRRpwm) +
                  ",\"rl\":" + String(curRLpwm) +
                  ",\"ev\":\"" + lastEvent + "\"}";
    server.send(200, "application/json", json);
  });

  server.begin();
}

void loop() {
  server.handleClient();

  if (!failsafeActive && (millis() - lastCommandMs > WATCHDOG_TIMEOUT_MS)) {
    stopAllMotors("WATCHDOG_STOP");
    Serial.println("WARN,FAILSAFE_STOP");
  }
}
