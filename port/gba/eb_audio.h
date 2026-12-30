#ifndef EB_AUDIO_H
#define EB_AUDIO_H

#include <stdint.h>

enum { EB_PCM_SAMPLES = 304, EB_PCM_VOICES = 8 };

typedef struct {
    const int8_t *pcm;
    uint32_t phase, step, length; /* 16.16 samples, entire buffer loops */
    int16_t left, right; /* signed gain, 256 = unity */
} eb_pcm_voice_t;

typedef struct {
    int8_t left[EB_PCM_SAMPLES+32], right[EB_PCM_SAMPLES+32];
} __attribute__((aligned(4))) eb_pcm_frame_t;

void eb_pcm_mix(eb_pcm_frame_t *out, eb_pcm_voice_t *voices, uint16_t stereo);
void eb_pcm_start(const eb_pcm_frame_t *first, uint16_t stereo);
void eb_pcm_swap(const eb_pcm_frame_t *next, uint16_t stereo);
void eb_pcm_stop(void);

#endif
