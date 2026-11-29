/*
  EVE eyes for Waveshare ESP32-C6-LCD-1.47 (ST7789, 172x320)

  Commands from the Raspberry Pi over USB serial (one per line, 115200 baud):
    STATE:IDLE       glowing tilted EVE eyes: blink, breathe, look around
    STATE:TALK       same eyes, livelier (faster blinks, little bounce)
    STATE:DOTS       loading spinner      (thinking)   - STATE:LOADING also works
    STATE:QUESTION   bobbing question mark
    STYLE:CALM       tilted oval eyes (default)
    STYLE:HAPPY      upturned smiling arcs
    BRIGHT:0-255     backlight brightness (capped at 50% = 128)
    PING             replies PONG (link check)

  Every valid command is answered with "OK <command>", unknown ones with "ERR <line>".
  On boot the board prints "EVE ready".

  Arduino IDE setup:
    - Boards Manager: "esp32" by Espressif (3.x)
    - Board: "ESP32C6 Dev Module"
    - Tools -> USB CDC On Boot: "Enabled"   (the sketch refuses to compile otherwise)
    - Libraries: "Adafruit ST7735 and ST7789 Library" + "Adafruit GFX Library"
*/

#if !defined(ARDUINO_USB_CDC_ON_BOOT) || (ARDUINO_USB_CDC_ON_BOOT == 0)
#error "Set Tools -> USB CDC On Boot -> Enabled, otherwise the Pi can't talk to the ESP32 over USB"
#endif

#include <Adafruit_GFX.h>
#include <Adafruit_ST7789.h>
#include <SPI.h>

// ---------- Waveshare ESP32-C6-LCD-1.47 display pins ----------
#define LCD_MOSI 6
#define LCD_SCLK 7
#define LCD_CS   14
#define LCD_DC   15
#define LCD_RST  21
#define LCD_BL   22

#define W 320          // landscape
#define H 172
#define ROTATION 1     // use 3 if the picture is upside down
#define WIFI_SSID "YOUR_WIFI_NAME"      // not used by the eyes; placeholder only
#define WIFI_PASS "YOUR_WIFI_PASSWORD"  // never commit a real password

#define MAX_BRIGHT 128 // 50% backlight (255 = 100%)

Adafruit_ST7789 tft(&SPI, LCD_CS, LCD_DC, LCD_RST);
GFXcanvas16 canvas(W, H);   // off-screen buffer, no flicker

// ---------- state ----------
enum Mode  { EYES, LOADING, QUESTION };
enum Style { CALM, HAPPY };

Mode  mode    = EYES;
Style style   = CALM;
bool  talking = false;

uint16_t BLUE, BLUE_DIM, BLACK_C;

// blinking
const unsigned long BLINK_MS = 180;
unsigned long nextBlink  = 0;
unsigned long blinkStart = 0;
bool blinking = false;
bool doubleBlink = false;    // sometimes blink twice quickly (cute!)

// looking around: eyes glide slowly towards a target spot
float lookX = 0, lookY = 0;        // where the eyes are now (pixels from centre)
float targetX = 0, targetY = 0;    // where they are going
unsigned long nextLook = 0;

// serial input
char lineBuf[48];
uint8_t lineLen = 0;

// ---------- helpers ----------
void scheduleBlink() {
  unsigned long gap = talking ? random(1500, 3000) : random(2500, 5500);
  if (doubleBlink) { gap = 120; doubleBlink = false; }   // second blink of a pair
  else if (random(100) < 25) doubleBlink = true;           // 1 in 4: blink twice
  nextBlink = millis() + gap;
}

void setEyes(bool talk) {
  mode = EYES;
  talking = talk;
  blinking = false;
  scheduleBlink();
}

// k = 0 -> dim blue, k = 1 -> bright blue
uint16_t blueShade(float k) {
  uint8_t r = 10 + (uint8_t)((40  - 10) * k);
  uint8_t g = 50 + (uint8_t)((170 - 50) * k);
  uint8_t b = 90 + (uint8_t)((255 - 90) * k);
  return tft.color565(r, g, b);
}

// ---------- drawing ----------

// mix two colours: k = 0 -> colour A, k = 1 -> colour B
uint16_t mix565(uint8_t r1, uint8_t g1, uint8_t b1,
                uint8_t r2, uint8_t g2, uint8_t b2, float k) {
  k = constrain(k, 0.0f, 1.0f);
  return tft.color565(r1 + (r2 - r1) * k, g1 + (g2 - g1) * k, b1 + (b2 - b1) * k);
}

// Where does a row cross a tilted oval?
// Oval centred at (0,0), half-width a, half-height b, turned by angle (cos c, sin sn).
// For the row at height y it returns true and the left/right x if the row hits the oval.
bool ovalRow(float y, float a, float b, float c, float sn, float &x1, float &x2) {
  float ia = 1.0f / (a * a), ib = 1.0f / (b * b);
  float A = c * c * ia + sn * sn * ib;
  float B = 2 * y * c * sn * (ia - ib);
  float C = y * y * (sn * sn * ia + c * c * ib) - 1;
  float D = B * B - 4 * A * C;
  if (D < 0) return false;
  float r = sqrtf(D);
  x1 = (-B - r) / (2 * A);
  x2 = (-B + r) / (2 * A);
  return true;
}

// draw the part [x1, x2] of a row, minus the part [c1, c2] (used for the happy cut)
void rowMinus(int y, float x1, float x2, bool cut, float c1, float c2, uint16_t col) {
  if (!cut || c2 <= x1 || c1 >= x2) {
    canvas.drawFastHLine((int)x1, y, (int)(x2 - x1) + 1, col);
    return;
  }
  if (c1 > x1) canvas.drawFastHLine((int)x1, y, (int)(c1 - x1) + 1, col);
  if (c2 < x2) canvas.drawFastHLine((int)c2, y, (int)(x2 - c2) + 1, col);
}

// One glowing EVE eye: a tilted oval with a soft halo, a bright core and
// horizontal scan-line stripes. angle in radians (+ = inner end lower for the left eye).
// happy = true cuts the bottom away with a second oval -> upturned smiling arc.
void drawOneEye(int cx, int cy, float a, float b, float angle, bool happy) {
  float c = cosf(angle), sn = sinf(angle);
  const float CUT_DY = b * 0.75f;        // how far down the "cut" oval sits (happy)

  uint16_t halo1 = tft.color565(4, 22, 45);
  uint16_t halo2 = tft.color565(10, 55, 110);
  uint16_t gapC  = tft.color565(6, 40, 85);     // colour of the dark stripes

  int top = cy - (int)(max(a, b) + 12), bot = cy + (int)(max(a, b) + 12);
  for (int y = max(0, top); y <= min(H - 1, bot); y++) {
    float ry = y - cy, x1, x2, c1 = 0, c2 = 0;
    bool cut = false;
    if (happy) cut = ovalRow(ry - CUT_DY, a * 1.15f, b, c, sn, c1, c2);
    if (cut) { c1 += cx; c2 += cx; }

    // outer halo, then inner halo
    if (ovalRow(ry, a + 9, b + 9, c, sn, x1, x2)) {
      float hc1 = c1 + 9, hc2 = c2 - 9;   // halo hugs the arc (smaller cut)
      rowMinus(y, cx + x1, cx + x2, cut && hc1 < hc2, hc1, hc2, halo1);
    }
    if (ovalRow(ry, a + 4, b + 4, c, sn, x1, x2)) {
      float hc1 = c1 + 4, hc2 = c2 - 4;
      rowMinus(y, cx + x1, cx + x2, cut && hc1 < hc2, hc1, hc2, halo2);
    }
    // the eye itself
    if (ovalRow(ry, a, b, c, sn, x1, x2)) {
      if (y % 4 == 3 && b > 10) {             // dark scan-line stripe (none while blinking)
        rowMinus(y, cx + x1, cx + x2, cut, c1, c2, gapC);
        continue;
      }
      // brighter towards the middle of the eye
      float k = 1.0f - fabsf(ry) / (b + 1);
      rowMinus(y, cx + x1, cx + x2, cut, c1, c2, mix565(15, 95, 220, 35, 150, 255, k));
      float i1, i2;                            // light-cyan core
      if (ovalRow(ry, a * 0.7f, b * 0.6f, c, sn, i1, i2))
        rowMinus(y, cx + i1, cx + i2, cut, c1, c2, mix565(40, 160, 255, 90, 200, 255, k));
    }
  }
}

// move the "look" target now and then, and glide towards it smoothly
void updateLook(unsigned long now) {
  if ((long)(now - nextLook) >= 0) {
    if (random(100) < 40) { targetX = 0; targetY = 0; }        // look straight ahead
    else {
      int range = talking ? 8 : 18;
      targetX = random(-range, range + 1);
      targetY = random(-range / 2, range / 2 + 1);
    }
    nextLook = now + (talking ? random(1200, 2500) : random(1800, 4500));
  }
  lookX += (targetX - lookX) * 0.12f;    // ease in: fast start, gentle stop
  lookY += (targetY - lookY) * 0.12f;
}

// both eyes
void drawEyes(float open, unsigned long t) {
  const float EYE_A = 46;          // half-width of an eye
  const float EYE_B = 32;          // half-height of an eye
  const float TILT  = 0.14f;       // tilt in radians (~8 degrees), eyes lean towards each other
  const int   GAP   = 168;         // distance between eye centres

  int cx = W / 2 + (int)lookX;
  int cy = 84 + (int)lookY;
  if (talking) cy += (int)(3 * sinf(t / 110.0f));   // little bounce while talking

  // breathing: eyes grow and shrink a tiny bit, very slowly
  float b = (EYE_B + 1.5f * sinf(t * 2 * PI / 3600.0f)) * open;
  b = max(b, 3.0f);

  // the eye on the side EVE looks towards gets a bit bigger (3D feel)
  float turn = lookX / 18.0f;   // -1 .. 1
  bool happy = (style == HAPPY && open > 0.5f);

  drawOneEye(cx - GAP / 2, cy, EYE_A - 4 * turn, b * (1 - 0.06f * turn),  TILT, happy);
  drawOneEye(cx + GAP / 2, cy, EYE_A + 4 * turn, b * (1 + 0.06f * turn), -TILT, happy);
}

// circular loading spinner: a bright "head" dot runs around the ring
// and leaves a fading, shrinking tail behind it
void drawLoading(unsigned long t) {
  const int N      = 10;      // dots in the ring
  const int RING   = 48;      // ring radius
  const int STEPMS = 80;      // time per step (lower = faster spin)
  const int cx = W / 2, cy = H / 2;

  int head = (t / STEPMS) % N;
  for (int i = 0; i < N; i++) {
    float a = i * 2.0f * PI / N - PI / 2;     // start at 12 o'clock, go clockwise
    int x = cx + (int)(RING * cosf(a));
    int y = cy + (int)(RING * sinf(a));

    int age = (head - i + N) % N;             // 0 = head, N-1 = oldest
    float k = 1.0f - age / (float)N;          // 1 .. ~0
    int r = 4 + (int)(6 * k);                 // 10 px head, 4 px tail
    canvas.fillCircle(x, y, r, blueShade(k));
  }
}

void drawQuestion(unsigned long t) {
  int bob = (int)(6 * sinf(t / 400.0f));
  canvas.setTextColor(BLUE);
  canvas.setTextSize(14);                       // 6x8 font * 14 = 84x112 px
  canvas.setCursor((W - 70) / 2, (H - 112) / 2 + bob);
  canvas.print('?');
}

// ---------- commands ----------
void reply(const char *prefix, const String &s) {
  Serial.print(prefix);
  Serial.println(s);
}

void handleLine(String s) {
  s.trim();
  if (s.length() == 0) return;
  s.toUpperCase();

  if (s == "PING") { Serial.println("PONG"); return; }

  if (s.startsWith("STATE:")) {
    String st = s.substring(6);
    if      (st == "IDLE")     setEyes(false);
    else if (st == "TALK")     setEyes(true);
    else if (st == "DOTS" || st == "LOADING") mode = LOADING;
    else if (st == "QUESTION") mode = QUESTION;
    else { reply("ERR ", s); return; }
    reply("OK ", s);
    return;
  }

  if (s.startsWith("STYLE:")) {
    String st = s.substring(6);
    if      (st == "CALM")  style = CALM;
    else if (st == "HAPPY") style = HAPPY;
    else { reply("ERR ", s); return; }
    if (mode != EYES) setEyes(talking);   // show the eyes when the style changes
    reply("OK ", s);
    return;
  }

  if (s.startsWith("BRIGHT:")) {
    int v = constrain(s.substring(7).toInt(), 0, MAX_BRIGHT);
    analogWrite(LCD_BL, v);
    reply("OK ", "BRIGHT:" + String(v));
    return;
  }

  reply("ERR ", s);
}

void readSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {            // works with \n, \r\n or \r
      if (lineLen > 0) {
        lineBuf[lineLen] = '\0';
        handleLine(String(lineBuf));
        lineLen = 0;
      }
    } else if (lineLen < sizeof(lineBuf) - 1) {
      lineBuf[lineLen++] = c;
    }
  }
}

// ---------- setup / loop ----------
void setup() {
  Serial.begin(115200);
  Serial.setTxTimeoutMs(0);     // never block if the Pi isn't listening

  pinMode(LCD_BL, OUTPUT);
  analogWrite(LCD_BL, MAX_BRIGHT);   // start at 50%

  SPI.begin(LCD_SCLK, -1, LCD_MOSI, LCD_CS);
  tft.init(172, 320);
  tft.setSPISpeed(40000000);
  tft.setRotation(ROTATION);
  tft.fillScreen(ST77XX_BLACK);

  BLUE     = tft.color565(40, 170, 255);
  BLUE_DIM = tft.color565(10, 50, 90);
  BLACK_C  = ST77XX_BLACK;

  randomSeed(esp_random());
  setEyes(false);

  delay(300);
  Serial.println("EVE ready");
}

void loop() {
  readSerial();

  static unsigned long lastFrame = 0;
  unsigned long now = millis();
  if (now - lastFrame < 33) return;   // ~30 fps
  lastFrame = now;

  canvas.fillScreen(BLACK_C);

  switch (mode) {
    case EYES: {
      float open = 1.0f;
      if (!blinking && (long)(now - nextBlink) >= 0) { blinking = true; blinkStart = now; }
      if (blinking) {
        float p = (now - blinkStart) / (float)BLINK_MS;
        if (p >= 1.0f) { blinking = false; scheduleBlink(); }
        else open = p < 0.5f ? 1.0f - 2 * p : 2 * p - 1.0f;
      }
      open = open * open * (3 - 2 * open);   // smoother, softer blink
      updateLook(now);
      drawEyes(open, now);
      break;
    }
    case LOADING:  drawLoading(now);  break;
    case QUESTION: drawQuestion(now); break;
  }

  tft.drawRGBBitmap(0, 0, canvas.getBuffer(), W, H);
}
