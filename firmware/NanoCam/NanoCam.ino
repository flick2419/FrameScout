#include <Arduino_OV767X.h>

static uint8_t pixels[160 * 120 * 2];
bool ready;

void setup() {
  Serial.begin(115200);
  ready = Camera.begin(QQVGA, RGB565, 5);
}

void loop() {
  if (!Serial || !Serial.available() || Serial.read() != 'F') return;
  if (!ready) {
    Serial.println("ERR");
    return;
  }
  Camera.readFrame(pixels);
  Serial.println("RGB565");
  Serial.write(pixels, sizeof(pixels));
}
