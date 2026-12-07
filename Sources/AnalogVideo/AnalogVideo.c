#include "AnalogVideo.h"
#include <math.h>
#include <stdlib.h>

enum { LINE_PIXELS = 720 };

typedef struct {
    double line_rate;
    double active_start_us;
    double active_duration_us;
    double color_subcarrier;
    double blank_us;
    double white_to_sync;
    unsigned leading_lines;
    unsigned field_height;
} VideoTiming;

struct G3AnalogDecoder {
    VideoTiming timing;
    double samples_per_us;
    double nominal_period;
    double line_period;
    float envelope_decay;
    float polarity;
    int previous_i;
    int previous_q;
    int8_t pending_i;
    bool have_iq;
    bool have_pending_i;
    float filtered;
    float floor;
    float ceiling;
    bool low;
    uint64_t clock;
    uint64_t pulse_start;
    uint64_t last_broad_pulse;
    uint64_t line_start;
    unsigned broad_pulses;
    unsigned line_number;
    bool have_line;
    bool in_vertical_sync;
    bool capturing;
    float *waveform;
    size_t waveform_mask;
    uint8_t *field;
    G3AnalogFieldHandler handler;
    void *context;
};

G3AnalogDecoder *g3_analog_create(
    G3AnalogStandard standard, uint32_t sample_rate, bool inverted,
    G3AnalogFieldHandler handler, void *context
) {
    if (!handler || sample_rate < G3_ANALOG_MIN_SAMPLE_RATE_HZ ||
        sample_rate > G3_ANALOG_MAX_SAMPLE_RATE_HZ) return NULL;
    VideoTiming timing;
    switch (standard) {
        case G3_ANALOG_PAL:
            timing = (VideoTiming) {
                .line_rate = 15625.0, .active_start_us = 10.5, .active_duration_us = 52.0,
                .color_subcarrier = 4433618.75, .blank_us = 9.25, .white_to_sync = 7.0 / 3.0,
                .leading_lines = 14, .field_height = 288
            };
            break;
        case G3_ANALOG_NTSC:
            timing = (VideoTiming) {
                .line_rate = 15750.0 * 1000.0 / 1001.0, .active_start_us = 9.5, .active_duration_us = 52.0,
                .color_subcarrier = 3579545.45, .blank_us = 8.9, .white_to_sync = 2.5,
                .leading_lines = 11, .field_height = 240
            };
            break;
        default:
            return NULL;
    }

    G3AnalogDecoder *decoder = calloc(1, sizeof(*decoder));
    if (!decoder) return NULL;
    decoder->timing = timing;
    decoder->samples_per_us = sample_rate / 1000000.0;
    decoder->nominal_period = sample_rate / timing.line_rate;
    decoder->line_period = decoder->nominal_period;
    decoder->envelope_decay = 1.0f / (0.003f * sample_rate);
    decoder->polarity = inverted ? -1.0f : 1.0f;
    decoder->handler = handler;
    decoder->context = context;

    size_t samples = 1;
    while (samples < 3 * decoder->nominal_period) samples *= 2;
    decoder->waveform_mask = samples - 1;
    decoder->waveform = calloc(samples, sizeof(*decoder->waveform));
    decoder->field = malloc(LINE_PIXELS * timing.field_height);
    if (!decoder->waveform || !decoder->field) {
        g3_analog_destroy(decoder);
        return NULL;
    }
    return decoder;
}

static float sample_waveform(const G3AnalogDecoder *decoder, double position) {
    uint64_t sample = (uint64_t)position;
    float fraction = (float)(position - sample);
    float a = decoder->waveform[sample & decoder->waveform_mask];
    float b = decoder->waveform[(sample + 1) & decoder->waveform_mask];
    return a + fraction * (b - a);
}

static float porch_level(const G3AnalogDecoder *decoder, double center) {
    double step = decoder->samples_per_us * 0.12;
    return (sample_waveform(decoder, center - step) +
            sample_waveform(decoder, center) +
            sample_waveform(decoder, center + step)) / 3.0f;
}

static bool recover_line(const G3AnalogDecoder *decoder, uint8_t *pixels, double period) {
    double scale = period / decoder->nominal_period;
    double samples_per_us = decoder->samples_per_us * scale;
    double start = (double)decoder->line_start;
    float sync = porch_level(decoder, start + 2.0 * samples_per_us);
    float blank = porch_level(decoder, start + decoder->timing.blank_us * samples_per_us);
    float white_span = (blank - sync) * (float)decoder->timing.white_to_sync;
    if (white_span < 0.025f) return false;

    // The half-cycle taps suppress the color subcarrier for the luma output.
    double half_cycle = decoder->samples_per_us * 500000.0 / decoder->timing.color_subcarrier;
    double active = start + decoder->timing.active_start_us * samples_per_us;
    double step = decoder->timing.active_duration_us * samples_per_us / LINE_PIXELS;
    for (unsigned x = 0; x < LINE_PIXELS; ++x) {
        double center = active + (x + 0.5) * step;
        float luma = 0.25f * sample_waveform(decoder, center - half_cycle) +
                     0.50f * sample_waveform(decoder, center) +
                     0.25f * sample_waveform(decoder, center + half_cycle);
        float level = fminf(1.0f, fmaxf(0.0f, (luma - blank) / white_span));
        pixels[x] = (uint8_t)(16 + 219 * level + 0.5f);
    }
    return true;
}

static void recover_sync(G3AnalogDecoder *decoder, uint64_t start, double width) {
    double pulse_us = width / decoder->samples_per_us;
    if (pulse_us > 21.0 && pulse_us < 32.0) {
        double interval = (double)(start - decoder->last_broad_pulse);
        double half_line = decoder->nominal_period / 2;
        if (decoder->broad_pulses == 0 || fabs(interval - half_line) > half_line * 0.14) {
            decoder->broad_pulses = 0;
        }
        decoder->last_broad_pulse = start;
        if (++decoder->broad_pulses == 3 && !decoder->in_vertical_sync) {
            decoder->in_vertical_sync = true;
            decoder->have_line = false;
            decoder->capturing = true;
            decoder->line_number = 0;
        }
        return;
    }
    if (pulse_us < 3.4 || pulse_us > 6.6) return;

    decoder->broad_pulses = 0;
    decoder->in_vertical_sync = false;
    if (decoder->have_line) {
        double period = (double)(start - decoder->line_start);
        if (period < decoder->line_period * 0.86) return;
        if (period > decoder->line_period * 1.14) {
            decoder->capturing = false;
            decoder->line_period = decoder->nominal_period;
        } else {
            // Use the measured edge for phase and a low-pass estimate for the line rate.
            decoder->line_period += (period - decoder->line_period) * 0.12;
            if (decoder->capturing && decoder->line_number >= decoder->timing.leading_lines) {
                unsigned row = decoder->line_number - decoder->timing.leading_lines;
                uint8_t *pixels = decoder->field + row * LINE_PIXELS;
                if (!recover_line(decoder, pixels, decoder->line_period)) {
                    decoder->capturing = false;
                } else if (row + 1 == decoder->timing.field_height) {
                    decoder->handler(decoder->field, LINE_PIXELS, decoder->timing.field_height, decoder->context);
                    decoder->capturing = false;
                }
            }
            if (decoder->capturing) ++decoder->line_number;
        }
    }
    decoder->line_start = start;
    decoder->have_line = true;
}

static void demodulate(G3AnalogDecoder *decoder, int i, int q) {
    int cross = decoder->previous_i * q - decoder->previous_q * i;
    int dot = decoder->previous_i * i + decoder->previous_q * q;
    decoder->previous_i = i;
    decoder->previous_q = q;
    if (!decoder->have_iq) {
        decoder->have_iq = true;
        return;
    }

    float sample = decoder->polarity * atan2f((float)cross, (float)dot);
    uint64_t position = decoder->clock++;
    decoder->waveform[position & decoder->waveform_mask] = sample;
    if (position == 0) {
        decoder->filtered = decoder->floor = decoder->ceiling = sample;
    } else {
        decoder->filtered += 0.45f * (sample - decoder->filtered);
    }

    float filtered = decoder->filtered;
    float decay = decoder->envelope_decay;
    decoder->floor = fminf(filtered, decoder->floor + decay * (filtered - decoder->floor));
    decoder->ceiling = fmaxf(filtered, decoder->ceiling + decay * (filtered - decoder->ceiling));
    float span = decoder->ceiling - decoder->floor;
    float threshold = decoder->floor + span * (decoder->low ? 0.23f : 0.17f);
    bool low = span > 0.025f && filtered < threshold;
    if (low && !decoder->low) {
        decoder->pulse_start = position;
    } else if (!low && decoder->low) {
        recover_sync(decoder, decoder->pulse_start, (double)(position - decoder->pulse_start));
    }
    decoder->low = low;
}

void g3_analog_feed(G3AnalogDecoder *decoder, const int8_t *bytes, size_t count) {
    if (!decoder || !bytes || count == 0) return;
    if (decoder->have_pending_i) {
        demodulate(decoder, decoder->pending_i, *bytes++);
        decoder->have_pending_i = false;
        --count;
    }
    while (count >= 2) {
        demodulate(decoder, bytes[0], bytes[1]);
        bytes += 2;
        count -= 2;
    }
    if (count == 1) {
        decoder->pending_i = *bytes;
        decoder->have_pending_i = true;
    }
}

void g3_analog_destroy(G3AnalogDecoder *decoder) {
    if (!decoder) return;
    free(decoder->field);
    free(decoder->waveform);
    free(decoder);
}
