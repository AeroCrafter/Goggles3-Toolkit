#ifndef ANALOG_VIDEO_H
#define ANALOG_VIDEO_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum {
    G3_ANALOG_MIN_SAMPLE_RATE_HZ = 10000000,
    G3_ANALOG_MAX_SAMPLE_RATE_HZ = 32000000
};

typedef enum {
    G3_ANALOG_PAL,
    G3_ANALOG_NTSC
} G3AnalogStandard;

typedef struct G3AnalogDecoder G3AnalogDecoder;

// Luma is a planar 720-wide field. The buffer is valid only during the callback.
// The callback runs synchronously in g3_analog_feed.
typedef void (*G3AnalogFieldHandler)(
    const uint8_t *luma, size_t width, size_t height, void *context
);

G3AnalogDecoder *g3_analog_create(
    G3AnalogStandard standard, uint32_t sample_rate, bool inverted,
    G3AnalogFieldHandler handler, void *context
);

// Accepts signed, interleaved 8-bit I/Q. An incomplete pair is held for the next call.
void g3_analog_feed(G3AnalogDecoder *decoder, const int8_t *bytes, size_t count);
void g3_analog_destroy(G3AnalogDecoder *decoder);

#endif
