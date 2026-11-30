#include "test_common.h"
#include "wcwidth/utf8.h"
#include <stdlib.h>
#include <string.h>

TEST(encode_roundtrip)
{
    const uint32_t cps[] = {'h', 0x00E9, 0x4E2D, 0x1F600};
    char stack[32];
    size_t len;
    size_t count;
    char *out;
    uint32_t dec[8];
    const uint32_t *back;

    out = wcwidth_encode_u32(cps, 4, stack, sizeof(stack), &len);
    ASSERT_NOT_NULL(out);
    ASSERT_EQ((int64_t) 10, (int64_t) len); /* 1 + 2 + 3 + 4 bytes */
    ASSERT_TRUE(out == stack);

    back = wcwidth_decode_u32(out, len, dec, 8, &count);
    ASSERT_EQ((int64_t) 4, (int64_t) count);
    ASSERT_EQ(0, memcmp(cps, back, sizeof(cps)));

    /* Invalid codepoints (surrogate, out of range) encode as U+FFFD. */
    {
        const uint32_t bad[] = {0xD800, 0x110000};

        out = wcwidth_encode_u32(bad, 2, stack, sizeof(stack), &len);
        ASSERT_NOT_NULL(out);
        ASSERT_EQ((int64_t) 6, (int64_t) len);
        ASSERT_EQ(0, memcmp(out, "\xef\xbf\xbd\xef\xbf\xbd", 6));
        ASSERT_TRUE(out == stack);
    }

    /* Overflowing the stack buffer heap-allocates; caller must free. */
    {
        uint32_t many[128];
        char small_stack[16];
        size_t i;

        for (i = 0; i < 128; i++) {
            many[i] = 0x4E2D; /* 3 bytes each */
        }
        out = wcwidth_encode_u32(many, 128, small_stack, sizeof(small_stack), &len);
        ASSERT_NOT_NULL(out);
        ASSERT_EQ((int64_t) (128 * 3), (int64_t) len);
        ASSERT_TRUE(out != small_stack);
        free(out);
    }
}

TEST(decode_malformed)
{
    static const char *const bad[] = {"\xf8",
                                      "\xff",
                                      "\xe2\x82",
                                      "\xe2\x28\xa1",
                                      "\xc0\xaf",
                                      "\xe0\x80\xaf",
                                      "\xf0\x80\x80\x80",
                                      "\xed\xa0\x80",
                                      "\xf4\x90\x80\x80"};
    size_t i;
    uint32_t cp = 0;

    ASSERT_EQ(0, wcwidth_utf8_decode_single("", 0, &cp));
    for (i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
        size_t used = wcwidth_utf8_decode_single(bad[i], strlen(bad[i]), &cp);

        ASSERT_EQ(0xFFFD, cp);
        ASSERT_TRUE(used >= 1 && used <= strlen(bad[i]));
    }
}

TEST(encode_u32_small_stack_grows_to_fit)
{
    const uint32_t cps[] = {'a', 0x1F600};
    char stack[8];
    char *out;
    size_t len = 0;

    out = wcwidth_encode_u32(cps, 2, stack, 1, &len);
    ASSERT_NOT_NULL(out);
    ASSERT_TRUE(out != stack);
    ASSERT_EQ((int64_t) 5, (int64_t) len);
    ASSERT_EQ(0, memcmp(out, "a\xf0\x9f\x98\x80", 5));
    free(out);
}

TEST(decode_u32_heap_empty)
{
    size_t count = 1;
    uint32_t *out = wcwidth_decode_u32_heap("", 0, &count);

    ASSERT_NOT_NULL(out);
    ASSERT_EQ((int64_t) 0, (int64_t) count);
    ASSERT_EQ((int64_t) 0, (int64_t) out[0]);
    free(out);
}

TEST(decode_single_null_out)
{
    ASSERT_EQ((int64_t) 3, (int64_t) wcwidth_utf8_decode_single("\xe4\xb8\xad", 3, NULL));
    ASSERT_EQ((int64_t) 1, (int64_t) wcwidth_utf8_decode_single("abc", 3, NULL));
}

TEST(decode_u32_null_stack)
{
    uint32_t *out;
    size_t count = 0;

    out = wcwidth_decode_u32("a", 1, NULL, 8, &count);
    ASSERT_NOT_NULL(out);
    ASSERT_EQ((int64_t) 1, (int64_t) count);
    ASSERT_EQ((int64_t) 'a', (int64_t) out[0]);
    free(out);
}

TEST(encode_u32_empty_heap)
{
    const uint32_t cps[] = {0};
    char *out;
    size_t len = 1;

    out = wcwidth_encode_u32(cps, 0, NULL, 0, &len);
    ASSERT_NOT_NULL(out);
    ASSERT_EQ((int64_t) 0, (int64_t) len);
    ASSERT_EQ((int64_t) 0, (int64_t) out[0]);
    free(out);
}

TEST(encode_u32_null_stack)
{
    const uint32_t cps[] = {'a', 'b'};
    char *out;
    size_t len = 0;

    out = wcwidth_encode_u32(cps, 2, NULL, 8, &len);
    ASSERT_NOT_NULL(out);
    ASSERT_EQ((int64_t) 2, (int64_t) len);
    ASSERT_EQ(0, memcmp(out, "ab", 2));
    free(out);
}

TEST(decode_u32_empty_stack)
{
    uint32_t stack[4];
    uint32_t *out;
    size_t count = 1;

    out = wcwidth_decode_u32("", 0, stack, 4, &count);
    ASSERT_TRUE(out == stack);
    ASSERT_EQ((int64_t) 0, (int64_t) count);
}

TEST(encode_u32_empty_stack)
{
    const uint32_t cps[] = {0};
    char stack[8];
    char *out;
    size_t len = 1;

    out = wcwidth_encode_u32(cps, 0, stack, 8, &len);
    ASSERT_TRUE(out == stack);
    ASSERT_EQ((int64_t) 0, (int64_t) len);
}

TEST(decode_u32_stack_overflow)
{
    uint32_t stack[2];
    uint32_t *out;
    size_t count = 0;

    out = wcwidth_decode_u32("abcdef", 6, stack, 2, &count);
    ASSERT_NOT_NULL(out);
    ASSERT_TRUE(out != stack);
    ASSERT_EQ((int64_t) 6, (int64_t) count);
    ASSERT_EQ((int64_t) 'a', (int64_t) out[0]);
    ASSERT_EQ((int64_t) 'f', (int64_t) out[5]);
    free(out);
}

static size_t
reference_valid_up_to(const unsigned char *buf, size_t len)
{
    size_t pos = 0;

    while (pos < len) {
        uint32_t cp;
        size_t used = wcwidth_utf8_decode_single((const char *) buf + pos, len - pos, &cp);
        bool canonical_fffd =
            used == 3 && buf[pos] == 0xEF && buf[pos + 1] == 0xBF && buf[pos + 2] == 0xBD;

        if (used == 0 || (cp == 0xFFFD && !canonical_fffd)) {
            return pos;
        }
        pos += used;
    }
    return pos;
}

static size_t
codepoint_start(const size_t *boundaries, size_t count, size_t offset)
{
    size_t i;

    for (i = 0; i + 1 < count; i++) {
        if (boundaries[i] <= offset && offset < boundaries[i + 1]) {
            return boundaries[i];
        }
    }
    return offset;
}

static size_t
build_mixed_valid(unsigned char *buf, size_t cap, size_t *boundaries, size_t boundary_cap,
                  size_t *count)
{
    static const uint32_t pattern[] = {'a',    0x00E9, 0x4E2D,  0x1F600, 'Z',
                                       0x0301, 0x20AC, 0x1F1FA, 0x7F,    0x00A0};
    size_t len = 0;
    size_t nb = 0;
    size_t k;

    boundaries[nb++] = 0;
    for (k = 0; len < cap && nb + 1 < boundary_cap; k++) {
        uint32_t cp = pattern[k % (sizeof pattern / sizeof pattern[0])];
        char enc[4];
        size_t n;

        if (wcwidth_encode_u32(&cp, 1, enc, sizeof enc, &n) != enc || len + n > cap) {
            break;
        }
        memcpy(buf + len, enc, n);
        len += n;
        boundaries[nb++] = len;
    }
    *count = nb;
    return len;
}

TEST(dfa_accepts_every_scalar_value)
{
    uint32_t cp;

    for (cp = 0; cp <= 0x10FFFF; cp++) {
        char enc[4];
        size_t n;
        size_t k;

        if (cp >= 0xD800 && cp <= 0xDFFF) {
            continue;
        }
        ASSERT_TRUE(wcwidth_encode_u32(&cp, 1, enc, sizeof enc, &n) == enc);
        ASSERT_TRUE(wcwidth_utf8_is_valid(enc, n));
        ASSERT_EQ((int64_t) n, (int64_t) wcwidth_utf8_valid_up_to(enc, n));
        for (k = 0; k < n; k++) {
            ASSERT_EQ(0, (int64_t) wcwidth_utf8_valid_up_to(enc, k));
        }
    }
}

TEST(dfa_rejects_invalid_sequences)
{
    static const char *const bad[] = {"\xf8",         "\xff",
                                      "\x80",         "\xe2\x82",
                                      "\xe2\x28\xa1", "\xc0\xaf",
                                      "\xe0\x80\xaf", "\xf0\x80\x80\x80",
                                      "\xed\xa0\x80", "\xf4\x90\x80\x80"};
    size_t i;

    for (i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
        size_t len = strlen(bad[i]);

        ASSERT_FALSE(wcwidth_utf8_is_valid(bad[i], len));
        ASSERT_TRUE(wcwidth_utf8_valid_up_to(bad[i], len) < len);
    }
}

TEST(dfa_valid_up_to_stops_before_broken_codepoint)
{
    unsigned char buf[256];
    unsigned char mod[256];
    size_t boundaries[128];
    size_t count = 0;
    size_t len = build_mixed_valid(buf, sizeof buf, boundaries, 128, &count);
    size_t p;

    ASSERT_TRUE(len >= 64);
    for (p = 0; p < len; p++) {
        size_t expected = codepoint_start(boundaries, count, p);

        memcpy(mod, buf, len);
        mod[p] = 0xFF;
        ASSERT_EQ((int64_t) expected, (int64_t) wcwidth_utf8_valid_up_to((char *) mod, len));
        ASSERT_EQ(expected == len, wcwidth_utf8_is_valid((char *) mod, len));
    }
}

TEST(dfa_valid_up_to_ignores_truncated_tail)
{
    unsigned char buf[256];
    size_t boundaries[128];
    size_t count = 0;
    size_t len = build_mixed_valid(buf, sizeof buf, boundaries, 128, &count);
    size_t k;

    ASSERT_TRUE(len >= 64);
    for (k = 0; k <= len; k++) {
        size_t expected = codepoint_start(boundaries, count, k);

        ASSERT_EQ((int64_t) expected, (int64_t) wcwidth_utf8_valid_up_to((char *) buf, k));
    }
}

TEST(dfa_matches_decoder_on_random_bytes)
{
    static const unsigned char interesting[] = {
        0x00, 0x41, 0x7F, 0x80, 0x8F, 0x90, 0x9F, 0xA0, 0xBF, 0xC0, 0xC1, 0xC2, 0xDF,
        0xE0, 0xE1, 0xEC, 0xED, 0xEE, 0xEF, 0xF0, 0xF1, 0xF3, 0xF4, 0xF5, 0xFF,
    };
    unsigned char buf[96];
    uint32_t rng = 0x9E3779B9u;
    int iter;

    for (iter = 0; iter < 50000; iter++) {
        size_t n;
        size_t i;

        rng ^= rng << 13;
        rng ^= rng >> 17;
        rng ^= rng << 5;
        n = rng % sizeof buf;
        for (i = 0; i < n; i++) {
            rng ^= rng << 13;
            rng ^= rng >> 17;
            rng ^= rng << 5;
            if (rng & 1u) {
                buf[i] = interesting[(rng >> 8) % (sizeof interesting)];
            }
            else {
                buf[i] = (unsigned char) (rng >> 8);
            }
        }
        ASSERT_EQ((int64_t) reference_valid_up_to(buf, n),
                  (int64_t) wcwidth_utf8_valid_up_to((char *) buf, n));
        ASSERT_EQ(reference_valid_up_to(buf, n) == n, wcwidth_utf8_is_valid((char *) buf, n));
    }
}

TEST(decode_u32_long_valid_matches_single_decode)
{
    unsigned char buf[256];
    size_t boundaries[128];
    size_t count = 0;
    size_t len = build_mixed_valid(buf, sizeof buf, boundaries, 128, &count);
    uint32_t stack[256];
    uint32_t expect[256];
    uint32_t *out;
    size_t decoded = 0;
    size_t pos = 0;
    size_t i;

    ASSERT_TRUE(len >= 64);
    ASSERT_TRUE(count > 1);
    for (i = 0; i + 1 < count; i++) {
        uint32_t cp;
        size_t used = wcwidth_utf8_decode_single((char *) buf + pos, len - pos, &cp);

        expect[i] = cp;
        pos += used;
    }

    out = wcwidth_decode_u32((char *) buf, len, stack, 256, &decoded);
    ASSERT_TRUE(out == stack);
    ASSERT_EQ((int64_t) (count - 1), (int64_t) decoded);
    ASSERT_EQ(0, memcmp(out, expect, decoded * sizeof(uint32_t)));

    decoded = 0;
    out = wcwidth_decode_u32((char *) buf, len, stack, 4, &decoded);
    ASSERT_NOT_NULL(out);
    ASSERT_TRUE(out != stack);
    ASSERT_EQ((int64_t) (count - 1), (int64_t) decoded);
    ASSERT_EQ(0, memcmp(out, expect, decoded * sizeof(uint32_t)));
    free(out);
}

TEST(utf8_validity_empty_input)
{
    ASSERT_TRUE(wcwidth_utf8_is_valid("", 0));
    ASSERT_TRUE(wcwidth_utf8_is_valid(NULL, 0));
    ASSERT_EQ(0, (int64_t) wcwidth_utf8_valid_up_to(NULL, 0));
}

int
main(void)
{
    RUN_TEST(encode_roundtrip);
    RUN_TEST(decode_malformed);
    RUN_TEST(encode_u32_small_stack_grows_to_fit);
    RUN_TEST(decode_u32_heap_empty);
    RUN_TEST(decode_single_null_out);
    RUN_TEST(decode_u32_null_stack);
    RUN_TEST(encode_u32_empty_heap);
    RUN_TEST(encode_u32_null_stack);
    RUN_TEST(decode_u32_empty_stack);
    RUN_TEST(encode_u32_empty_stack);
    RUN_TEST(decode_u32_stack_overflow);
    RUN_TEST(dfa_accepts_every_scalar_value);
    RUN_TEST(dfa_rejects_invalid_sequences);
    RUN_TEST(dfa_valid_up_to_stops_before_broken_codepoint);
    RUN_TEST(dfa_valid_up_to_ignores_truncated_tail);
    RUN_TEST(dfa_matches_decoder_on_random_bytes);
    RUN_TEST(decode_u32_long_valid_matches_single_decode);
    RUN_TEST(utf8_validity_empty_input);
    return test_summary();
}
