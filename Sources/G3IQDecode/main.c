#include "AnalogVideo.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { FRAME_WIDTH = 1920, FRAME_HEIGHT = 1080, ACTIVE_WIDTH = 1440 };

typedef struct {
    const char *rate;
    uint8_t *frame;
    size_t frames;
    bool failed;
} Output;

static void write_field(const uint8_t *luma, size_t width, size_t height, void *context) {
    Output *output = context;
    if (output->failed) return;
    if (output->frames == 0 &&
        fprintf(stdout, "YUV4MPEG2 W%d H%d F%s Ip A1:1 Cmono\n", FRAME_WIDTH, FRAME_HEIGHT, output->rate) < 0) {
        output->failed = true;
        return;
    }

    // Expand each field into a progressive frame and keep the 4:3 picture centered.
    for (size_t y = 0; y < FRAME_HEIGHT; ++y) {
        size_t location = y * (height - 1);
        size_t top = location / (FRAME_HEIGHT - 1);
        size_t fraction = location % (FRAME_HEIGHT - 1);
        size_t bottom = top < height - 1 ? top + 1 : top;
        uint8_t *row = output->frame + y * FRAME_WIDTH + (FRAME_WIDTH - ACTIVE_WIDTH) / 2;
        for (size_t x = 0; x < width; ++x) {
            unsigned sample = (unsigned)(
                (luma[top * width + x] * (FRAME_HEIGHT - 1 - fraction) +
                 luma[bottom * width + x] * fraction + (FRAME_HEIGHT - 1) / 2) / (FRAME_HEIGHT - 1)
            );
            row[2 * x] = (uint8_t)sample;
            row[2 * x + 1] = (uint8_t)sample;
        }
    }

    if (fputs("FRAME\n", stdout) == EOF ||
        fwrite(output->frame, 1, FRAME_WIDTH * FRAME_HEIGHT, stdout) != FRAME_WIDTH * FRAME_HEIGHT) {
        output->failed = true;
    } else {
        ++output->frames;
    }
}

static void usage(FILE *stream) {
    fputs("Usage: g3-iq-decode pal|ntsc SAMPLE_RATE_HZ [--invert]\n"
          "Reads interleaved signed 8-bit I/Q from stdin and writes 1080p YUV4MPEG2 luma to stdout.\n", stream);
}

int main(int argc, const char *argv[]) {
    if (argc == 2 && strcmp(argv[1], "--help") == 0) {
        usage(stdout);
        return 0;
    }
    if (argc < 3 || argc > 4 || (argc == 4 && strcmp(argv[3], "--invert") != 0)) {
        usage(stderr);
        return 2;
    }

    G3AnalogStandard standard;
    Output output = {0};
    if (strcmp(argv[1], "pal") == 0) {
        standard = G3_ANALOG_PAL;
        output.rate = "50:1";
    } else if (strcmp(argv[1], "ntsc") == 0) {
        standard = G3_ANALOG_NTSC;
        output.rate = "60000:1001";
    } else {
        usage(stderr);
        return 2;
    }

    char *suffix;
    errno = 0;
    unsigned long rate = strtoul(argv[2], &suffix, 10);
    if (errno != 0 || *suffix != '\0' ||
        rate < G3_ANALOG_MIN_SAMPLE_RATE_HZ || rate > G3_ANALOG_MAX_SAMPLE_RATE_HZ) {
        fprintf(stderr, "Expected a sample rate between %d and %d Hz.\n",
                G3_ANALOG_MIN_SAMPLE_RATE_HZ, G3_ANALOG_MAX_SAMPLE_RATE_HZ);
        return 2;
    }

    output.frame = malloc(FRAME_WIDTH * FRAME_HEIGHT);
    G3AnalogDecoder *decoder = g3_analog_create(standard, (uint32_t)rate, argc == 4, write_field, &output);
    if (!output.frame || !decoder) {
        fputs("Could not allocate the decoder.\n", stderr);
        free(output.frame);
        g3_analog_destroy(decoder);
        return 1;
    }
    memset(output.frame, 16, FRAME_WIDTH * FRAME_HEIGHT);

    int8_t buffer[65536];
    bool incomplete_pair = false;
    size_t count;
    while (!output.failed && (count = fread(buffer, 1, sizeof(buffer), stdin)) != 0) {
        g3_analog_feed(decoder, buffer, count);
        if (count % 2 != 0) incomplete_pair = !incomplete_pair;
    }
    g3_analog_destroy(decoder);
    free(output.frame);

    if (output.failed || fflush(stdout) == EOF || ferror(stdin)) {
        fputs("I/O failed while decoding the I/Q stream.\n", stderr);
        return 1;
    }
    if (incomplete_pair) {
        fputs("The I/Q input ended with an incomplete sample.\n", stderr);
        return 1;
    }
    if (output.frames == 0) {
        fputs("No complete video field found. Check the TV standard, sample rate, and FM polarity.\n", stderr);
        return 3;
    }
    return 0;
}
