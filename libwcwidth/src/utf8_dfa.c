/*
 * UTF-8 validation as a table driven automaton.
 *
 * The transition table maps a byte to a 32 bit word.  A state is the low five
 * bits of such a word, so one transition is a table lookup and a shift:
 *
 *     next = UTF8_DFA[byte] >> (state & 31)
 *
 * The table is intentionally not minimal and has no single error state: the
 * twenty invalid states are required to stay invalid on every byte, so a
 * validity test is one bit test of UTF8_DFA_VALID.  The special states for
 * E0, ED, F0 and F4 reject overlong forms, surrogates and values above
 * U+10FFFF.  See https://orlp.net/blog/utf8-dfa/ for the construction.
 *
 * Validation runs two interleaved automata over a 32 byte window that overlap
 * by four bytes, the longest codepoint.  The first run starts from the real
 * state and validates the overlap; the second starts from the sync state and
 * lands in the real state after the window.
 */
#include "wcwidth/utf8.h"

#include <stddef.h>
#include <stdint.h>

#define UTF8_DFA_ACCEPT 2u
#define UTF8_DFA_SYNC 16u

static const uint32_t UTF8_DFA[256] = {
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a, 0xcae2bb8a,
    0xaef05f22, 0xaef05f22, 0xaef05f22, 0xaef05f22, 0xaef05f22, 0xaef05f22, 0xaef05f22, 0xaef05f22,
    0xaef05f22, 0xaef05f22, 0xaef05f22, 0xaef05f22, 0xaef05f22, 0xaef05f22, 0xaef05f22, 0xaef05f22,
    0xbff05f22, 0xbff05f22, 0xbff05f22, 0xbff05f22, 0xbff05f22, 0xbff05f22, 0xbff05f22, 0xbff05f22,
    0xbff05f22, 0xbff05f22, 0xbff05f22, 0xbff05f22, 0xbff05f22, 0xbff05f22, 0xbff05f22, 0xbff05f22,
    0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22,
    0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22,
    0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22,
    0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22, 0xbf905f22,
    0xc6318cbb, 0xc6318cbb, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637,
    0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637,
    0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637,
    0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637, 0xcb8dc637,
    0xc6565dd9, 0xc8c7771d, 0xc8c7771d, 0xc8c7771d, 0xc8c7771d, 0xc8c7771d, 0xc8c7771d, 0xc8c7771d,
    0xc8c7771d, 0xc8c7771d, 0xc8c7771d, 0xc8c7771d, 0xc8c7771d, 0xc63318cc, 0xc8c7771d, 0xc8c7771d,
    0xcbbaeeeb, 0xc8c97725, 0xc8c97725, 0xc8c97725, 0xc6546551, 0xc6318cbb, 0xc6318cbb, 0xc6318cbb,
    0xc6318cbb, 0xc6318cbb, 0xc6318cbb, 0xc6318cbb, 0xc6318cbb, 0xc6318cbb, 0xc6318cbb, 0xc6318cbb,
};

/* Bit n is set when the state n is reachable from valid input. */
#define UTF8_DFA_VALID 0x4459a285u
/* Two bits at ((state + 12) & 31): bytes of a partial codepoint consumed. */
#define UTF8_DFA_PARTIAL 0x92283845u

static uint32_t
utf8_dfa_step(uint32_t state, unsigned char byte)
{
    return UTF8_DFA[byte] >> (state & 31u);
}

static bool
utf8_dfa_is_error(uint32_t state)
{
    return ((UTF8_DFA_VALID >> (state & 31u)) & 1u) == 0;
}

static unsigned
utf8_dfa_partial(uint32_t state)
{
    return (unsigned) ((UTF8_DFA_PARTIAL >> ((state + 12u) & 31u)) & 3u);
}

size_t
wcwidth_utf8_valid_up_to(const char *s, size_t len)
{
    const unsigned char *buf = (const unsigned char *) s;
    uint32_t state = UTF8_DFA_ACCEPT;
    size_t i = 0;

    while (len - i >= 32) {
        uint32_t a = state;
        uint32_t b = UTF8_DFA_SYNC;
        int j;

        for (j = 0; j < 18; j++) {
            a = utf8_dfa_step(a, buf[i + (size_t) j]);
            b = utf8_dfa_step(b, buf[i + (size_t) j + 14]);
        }
        if (utf8_dfa_is_error(a) | utf8_dfa_is_error(b)) {
            break;
        }
        state = b;
        i += 32;
    }

    while (i < len) {
        uint32_t next = utf8_dfa_step(state, buf[i]);
        if (utf8_dfa_is_error(next)) {
            break;
        }
        state = next;
        i++;
    }

    return i - utf8_dfa_partial(state);
}

bool
wcwidth_utf8_is_valid(const char *s, size_t len)
{
    return wcwidth_utf8_valid_up_to(s, len) == len;
}
