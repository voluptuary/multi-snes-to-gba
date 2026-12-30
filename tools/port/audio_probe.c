#include "eb_audio.h"
#include "eb_video.h"

volatile uint32_t audio_stats[4];
static eb_pcm_voice_t voices[EB_PCM_VOICES];
eb_pcm_frame_t audio_frames[2] __attribute__((section(".ewram")));
static int8_t noise[EB_PCM_VOICES][256] __attribute__((section(".ewram")));

static uint32_t cycles(void)
{
    uint16_t hi, lo;
    do {
        hi = IO(0x10c);
        lo = IO(0x108);
    } while (hi != IO(0x10c));
    return ((uint32_t)hi << 16) | lo;
}

static void prepare(uint16_t mode)
{
    uint32_t seed = 1;
    for (uint16_t c = 0; c < EB_PCM_VOICES; ++c) {
        for (uint16_t i = 0; i < 256; ++i) {
            seed = seed*1664525u+1013904223u;
            noise[c][i] = (int8_t)(seed >> 24);
        }
        voices[c] = (eb_pcm_voice_t){
            noise[c], 0, 32768u+c*7439u, 256u << 16,
            mode == 2 ? 0 : 72-8*c, mode == 1 ? 0 : 16+8*c
        };
    }
}

int main(void)
{
    IO(0x10e) = 0x84;
    IO(0x10a) = 0x80;
    uint16_t mode = 0, stereo = 0, playing = 0;
    for (;;) {
        eb_vblank();
        uint16_t requested = ~IO(0x130) & 7;
        if (requested != mode) {
            eb_pcm_stop();
            mode = requested;
            stereo = mode != 4;
            playing = 0;
            audio_stats[0] = mode;
            audio_stats[1] = audio_stats[2] = audio_stats[3] = 0;
            if (mode) {
                prepare(mode);
                eb_pcm_mix(audio_frames, voices, stereo);
                eb_pcm_start(audio_frames, stereo);
            }
        } else if (mode) {
            playing ^= 1;
            eb_pcm_swap(audio_frames+playing, stereo);
        }
        if (!mode) continue;
        uint32_t start = cycles();
        eb_pcm_mix(audio_frames+(playing^1), voices, stereo);
        uint32_t elapsed = cycles()-start;
        if (elapsed > audio_stats[2]) audio_stats[2] = elapsed;
        if (elapsed >= 280896) ++audio_stats[3];
        ++audio_stats[1];
    }
}
