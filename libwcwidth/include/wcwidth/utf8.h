/*
 * UTF-8 decoding and encoding.
 */
#ifndef WCWIDTH_UTF8_H
#define WCWIDTH_UTF8_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/*
 * Length of the longest prefix of *s* that is complete, valid UTF-8.
 *
 * On success the return value is *len*.  When *s* holds invalid or truncated
 * bytes, the return value is the offset of the first byte that is not part of
 * a complete codepoint, so a replacement character can be inserted there.
 * Reads at most *len* bytes; *s* may be NULL when *len* is 0.
 */
size_t wcwidth_utf8_valid_up_to(const char *s, size_t len);

/*
 * Return true when all *len* bytes of *s* are valid UTF-8.
 *
 * Accepts exactly the byte sequences that wcwidth_utf8_decode_single() decodes
 * without producing U+FFFD.
 */
bool wcwidth_utf8_is_valid(const char *s, size_t len);

/*
 * Decode one UTF-8 codepoint from *s* (at most *len* bytes).  Returns the
 * number of bytes consumed (1-4).  On error or truncation, *cp_out* is set to
 * U+FFFD and the return value is the number of bytes to skip (1 for a bad
 * leading byte, the remaining length for a truncated sequence, or 0 when
 * *len* is 0).
 *
 * *s* must not be NULL.  *cp_out* may be NULL to consume the sequence and
 * query the length of the next character.
 */
size_t wcwidth_utf8_decode_single(const char *s, size_t len, uint32_t *cp_out);

/*
 * Decode *utf8* into a codepoint array.  The caller provides *stack* (up to
 * *stack_cap* entries) as scratch space; when the result fits it is returned
 * in *stack* (no allocation), otherwise a heap buffer is allocated.  The
 * caller must free() the result only when it is not *stack*; freeing *stack*
 * is undefined behavior.  Sets *count* and returns NULL on allocation
 * failure.
 *
 * *utf8* and *count* must not be NULL; *count* is required because the
 * returned array carries no terminator.  A *stack* of NULL forces the heap
 * path.  When *n* is 0 and *stack* is NULL, the result is a freeable array
 * with *count* set to 0.
 *
 * The result type allows a plain free() release, matching wcwidth_encode_u32()
 * below.  Treat the contents as read-only.
 *
 * Decoding reads exactly *n* bytes.  A NUL byte counts as an ordinary
 * zero-width codepoint in any position; pass strlen(utf8) for a C string.
 */
uint32_t *wcwidth_decode_u32(const char *utf8, size_t n, uint32_t *stack, size_t stack_cap,
                             size_t *count);

/*
 * Decode *utf8* into a malloc'd codepoint array (one free()).  Returns the
 * array and sets *count*, or NULL on allocation failure.  An *n* of 0 returns
 * a freeable array with *count* set to 0.
 *
 * Follows the length and NUL semantics of wcwidth_decode_u32().
 */
uint32_t *wcwidth_decode_u32_heap(const char *utf8, size_t n, size_t *count);

/*
 * Encode *codepoints* (n entries) to UTF-8.  The caller provides *stack* (up
 * to *stack_cap* bytes) as scratch space; when the result fits it is returned
 * in *stack* (no allocation), otherwise a heap buffer is allocated.  The
 * caller must free() the result only when it is not *stack*; freeing *stack*
 * is undefined behavior.  Sets *out_len* and returns NULL on allocation
 * failure.  An *n* of 0 returns a freeable buffer with *out_len* set to 0.
 *
 * *codepoints* and *out_len* must not be NULL; *out_len* is required because
 * the returned bytes carry no terminator.  A *stack* of NULL forces the heap
 * path.
 *
 * Encoding writes exactly *n* codepoints: a U+0000 becomes a NUL byte, so the
 * output can contain embedded NUL bytes.  Invalid codepoints (lone surrogates
 * and values above U+10FFFF) are encoded as U+FFFD.
 */
char *wcwidth_encode_u32(const uint32_t *codepoints, size_t n, char *stack, size_t stack_cap,
                         size_t *out_len);

#ifdef __cplusplus
}
#endif

#endif /* WCWIDTH_UTF8_H */
