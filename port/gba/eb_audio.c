#include "eb_audio.h"
#include "eb_video.h"

static int32_t left_mix[EB_PCM_SAMPLES], right_mix[EB_PCM_SAMPLES];

static inline int8_t clip(int32_t value)
{
    return value < -128 ? -128 : value > 127 ? 127 : (int8_t)value;
}

__attribute__((section(".iwram.c"), target("arm"), noinline))
void eb_pcm_mix(eb_pcm_frame_t *out, eb_pcm_voice_t *voices, uint16_t stereo)
{
    for (uint16_t i = 0; i < EB_PCM_SAMPLES; ++i) {
        left_mix[i] = 0;
        if (stereo) right_mix[i] = 0;
    }
    for (uint16_t c = 0; c < EB_PCM_VOICES; ++c) {
        eb_pcm_voice_t *voice = voices+c;
        uint32_t phase = voice->phase, step = voice->step, length = voice->length;
        if (!voice->pcm || !length || phase >= length || step > length) continue;
        int32_t l = stereo ? voice->left : voice->left+voice->right;
        int32_t r = voice->right;
        for (uint16_t i = 0; i < EB_PCM_SAMPLES; ++i) {
            int32_t sample = voice->pcm[phase >> 16];
            left_mix[i] += sample*l;
            if (stereo) right_mix[i] += sample*r;
            phase = phase >= length-step ? phase-(length-step) : phase+step;
        }
        voice->phase = phase;
    }
    for (uint16_t i = 0; i < EB_PCM_SAMPLES; ++i) {
        out->left[i] = clip(left_mix[i] >> (stereo ? 8 : 9));
        if (stereo) out->right[i] = clip(right_mix[i] >> 8);
    }
}

static void feed(uint32_t channel, const int8_t *samples)
{
    volatile uint32_t *dma = (volatile uint32_t *)(0x040000bc+12*channel);
    dma[0] = (uint32_t)samples;
    dma[1] = 0x040000a0+4*channel;
    __asm__ volatile("" ::: "memory");
    dma[2] = 0xb6400004;
    __asm__ volatile("nop\nnop" ::: "memory");
}

void eb_pcm_swap(const eb_pcm_frame_t *next, uint16_t stereo)
{
    IO(0xc6) = IO(0xd2) = 0;
    feed(0, next->left);
    if (stereo) feed(1, next->right);
}

void eb_pcm_stop(void)
{
    IO(0x102) = 0;
    IO(0xc6) = IO(0xd2) = 0;
    IO(0x82) = 0x8800;
    IO(0x84) = 0;
}

void eb_pcm_start(const eb_pcm_frame_t *first, uint16_t stereo)
{
    eb_pcm_stop();
    IO(0x84) = 0x80;
    IO(0x80) = 0;
    IO(0x88) = 0x200;
    IO(0x82) = stereo ? 0x9a0c : 0x8b04;
    /* 304 samples × 924 cycles = one field. Start 20 samples after
     * VBlank so FIFO refills straddle the swap without reading ahead. */
    while (IO(6) != 175) {}
    eb_pcm_swap(first, stereo);
    IO(0x100) = (uint16_t)-924;
    IO(0x102) = 0x80;
}
