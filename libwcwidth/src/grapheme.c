/*
 * Grapheme cluster segmentation for UTF-8 text.
 *
 * Implements the UAX #29 grapheme cluster boundary algorithm using pre-computed
 * Unicode tables.
 */
#include "wcwidth/grapheme.h"
#include "wcwidth/table_types.h"
#include "wcwidth/tables.h"
#include "wcwidth/utf8.h"

#include "wcwidth_assert.h"

#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdlib.h>

typedef enum
{
    GCB_OTHER = 0,
    GCB_CR = 1,
    GCB_LF = 2,
    GCB_CONTROL = 3,
    GCB_EXTEND = 4,
    GCB_ZWJ = 5,
    GCB_REGIONAL_INDICATOR = 6,
    GCB_PREPEND = 7,
    GCB_SPACING_MARK = 8,
    GCB_L = 9,
    GCB_V = 10,
    GCB_T = 11,
    GCB_LV = 12,
    GCB_LVT = 13,
} gcb_t;

/* The generated table stores these values directly. */
_Static_assert(GCB_OTHER == WCWIDTH_GCB_OTHER, "gcb_t drifted from generated classes");
_Static_assert(GCB_CR == WCWIDTH_GCB_CR, "gcb_t drifted from generated classes");
_Static_assert(GCB_LF == WCWIDTH_GCB_LF, "gcb_t drifted from generated classes");
_Static_assert(GCB_CONTROL == WCWIDTH_GCB_CONTROL, "gcb_t drifted from generated classes");
_Static_assert(GCB_EXTEND == WCWIDTH_GCB_EXTEND, "gcb_t drifted from generated classes");
_Static_assert(GCB_ZWJ == WCWIDTH_GCB_ZWJ, "gcb_t drifted from generated classes");
_Static_assert(GCB_REGIONAL_INDICATOR == WCWIDTH_GCB_REGIONAL_INDICATOR,
               "gcb_t drifted from generated classes");
_Static_assert(GCB_PREPEND == WCWIDTH_GCB_PREPEND, "gcb_t drifted from generated classes");
_Static_assert(GCB_SPACING_MARK == WCWIDTH_GCB_SPACINGMARK, "gcb_t drifted from generated classes");
_Static_assert(GCB_L == WCWIDTH_GCB_L, "gcb_t drifted from generated classes");
_Static_assert(GCB_V == WCWIDTH_GCB_V, "gcb_t drifted from generated classes");
_Static_assert(GCB_T == WCWIDTH_GCB_T, "gcb_t drifted from generated classes");
_Static_assert(GCB_LV == WCWIDTH_GCB_LV, "gcb_t drifted from generated classes");
_Static_assert(GCB_LVT == WCWIDTH_GCB_LVT, "gcb_t drifted from generated classes");

#define MAX_GRAPHEME_SCAN 16

struct wcwidth_grapheme_iter_t
{
    const char *text;         /* original UTF-8 text buffer */
    size_t text_len;          /* original byte length */
    size_t cp_count;          /* number of pre-decoded codepoints */
    uint32_t *cp;             /* pre-decoded codepoints (malloc'd) */
    size_t *cp_offsets;       /* byte offset of each codepoint (malloc'd) */
    size_t cp_idx;            /* current codepoint index */
    size_t cluster_start_idx; /* codepoint index where current cluster starts */
    unsigned state;           /* grapheme boundary automaton state */
    bool exhausted;
    bool owns_cp; /* false when 'cp' is the caller's array (_u32 form) */
};

static gcb_t gcb_of(uint32_t ucs);

/*
 * Pre-decode *text* of length *len* into arrays of codepoints and byte offsets.
 * Sets *cp_out, *offsets_out, *count_out. The caller must free both arrays.
 * Returns true on success, false on allocation failure.
 */
static bool
predecode(const char *text, size_t len, uint32_t **cp_out, size_t **offsets_out, size_t *count_out)
{
    size_t cap = len; /* Each byte is at most one codepoint */
    uint32_t *cp;
    size_t *offsets;
    size_t pos = 0;
    size_t count = 0;

    cp = malloc(cap * sizeof(uint32_t));
    offsets = malloc(cap * sizeof(size_t));
    if (cp == NULL || offsets == NULL) {
        free(cp);
        free(offsets);
        return false;
    }

    while (pos < len) {
        uint32_t ucs;
        size_t blen;

        blen = wcwidth_utf8_decode_single(text + pos, len - pos, &ucs);
        if (ucs == 0xFFFD && (blen < 3 || (unsigned char) text[pos] != 0xEF)) {
            /* Malformed input: consume one byte as the raw value, matching
             * the pre-decode contract for invalid sequences. */
            ucs = (unsigned char) text[pos];
            blen = 1;
        }

        cp[count] = ucs;
        offsets[count] = pos;
        count++;
        pos += blen;
    }

    *cp_out = cp;
    *offsets_out = offsets;
    *count_out = count;
    return true;
}

static gcb_t
gcb_of(uint32_t ucs)
{
    /* Below U+0300 no Extend, ZWJ, Prepend, SpacingMark, Hangul or RI exists,
     * so the class is one of four values and no table lookup is needed. */
    if (ucs < 0x300) {
        if (ucs == 0x0D) {
            return GCB_CR;
        }
        if (ucs == 0x0A) {
            return GCB_LF;
        }
        if (ucs == 0x00AD) { /* SOFT HYPHEN, the only Control in U+00A0..U+02FF */
            return GCB_CONTROL;
        }
        if (ucs < 0x20 || (ucs >= 0x7F && ucs < 0xA0)) {
            return GCB_CONTROL;
        }
        return GCB_OTHER;
    }
    return (gcb_t) wcwidth_gcb_class(ucs);
}

wcwidth_grapheme_iter_t *
wcwidth_grapheme_iter_new(const char *utf8, size_t len)
{
    wcwidth_grapheme_iter_t *iter;

    iter = malloc(sizeof(wcwidth_grapheme_iter_t));
    if (iter == NULL) {
        return NULL;
    }

    iter->text = utf8;
    iter->text_len = len;
    iter->owns_cp = true;

    if (len == 0) {
        iter->cp = NULL;
        iter->cp_offsets = NULL;
        iter->cp_count = 0;
        iter->cp_idx = 0;
        iter->cluster_start_idx = 0;
        iter->state = WCWIDTH_GRAPHEME_DFA_START;
        iter->exhausted = true;
        return iter;
    }

    if (!predecode(utf8, len, &iter->cp, &iter->cp_offsets, &iter->cp_count)) {
        free(iter);
        return NULL;
    }

    iter->cp_idx = 0;
    iter->cluster_start_idx = 0;
    iter->state = WCWIDTH_GRAPHEME_DFA_START;
    iter->exhausted = false;

    return iter;
}

wcwidth_grapheme_iter_t *
wcwidth_grapheme_iter_new_u32(const uint32_t *codepoints, size_t n)
{
    wcwidth_grapheme_iter_t *iter;

    iter = malloc(sizeof(wcwidth_grapheme_iter_t));
    if (iter == NULL) {
        return NULL;
    }

    /* A codepoint index is its own offset, so no offsets table; 'cp' belongs
     * to the caller. */
    iter->text = NULL;
    iter->text_len = 0;
    iter->cp = (uint32_t *) codepoints;
    iter->cp_offsets = NULL;
    iter->cp_count = (codepoints == NULL) ? 0 : n;
    iter->cp_idx = 0;
    iter->cluster_start_idx = 0;
    iter->state = WCWIDTH_GRAPHEME_DFA_START;
    iter->owns_cp = false;

    if (iter->cp_count == 0) {
        iter->exhausted = true;
        return iter;
    }

    iter->exhausted = false;
    return iter;
}

void
wcwidth_grapheme_iter_free(wcwidth_grapheme_iter_t *iter)
{
    if (iter == NULL)
        return;
    if (iter->owns_cp) {
        free(iter->cp);
        free(iter->cp_offsets);
    }
    free(iter);
}

/*
 * Next cluster as the codepoint index range [*out_start*, *out_end*), false
 * when exhausted.  The UTF-8 form maps the result back through cp_offsets.
 */
static bool
grapheme_next_indices(wcwidth_grapheme_iter_t *iter, size_t *out_start, size_t *out_end)
{
    if (iter == NULL || iter->exhausted || iter->cp_count == 0) {
        if (iter != NULL) {
            iter->exhausted = true;
        }
        return false;
    }

    while (iter->cp_idx < iter->cp_count) {
        unsigned cls = wcwidth_grapheme_class(iter->cp[iter->cp_idx]);
        unsigned value = wcwidth_grapheme_transition(cls, iter->state);

        iter->state = value & WCWIDTH_GRAPHEME_DFA_STATE_MASK;
        if (value & WCWIDTH_GRAPHEME_DFA_BREAK_BIT) {
            *out_start = iter->cluster_start_idx;
            *out_end = iter->cp_idx;
            iter->cluster_start_idx = iter->cp_idx;
            iter->cp_idx++;
            return true;
        }
        iter->cp_idx++;
    }

    /* Yield the final cluster */
    iter->exhausted = true;
    *out_start = iter->cluster_start_idx;
    *out_end = iter->cp_count;
    return true;
}

const char *
wcwidth_grapheme_next(wcwidth_grapheme_iter_t *iter, size_t *out_len)
{
    size_t start_idx;
    size_t end_idx;
    size_t start_off;
    size_t end_off;

    if (!grapheme_next_indices(iter, &start_idx, &end_idx)) {
        return NULL;
    }

    start_off = iter->cp_offsets[start_idx];
    end_off = (end_idx < iter->cp_count) ? iter->cp_offsets[end_idx] : iter->text_len;

    if (out_len != NULL) {
        *out_len = end_off - start_off;
    }
    return iter->text + start_off;
}

const uint32_t *
wcwidth_grapheme_next_u32(wcwidth_grapheme_iter_t *iter, size_t *out_len)
{
    size_t start_idx;
    size_t end_idx;

    if (!grapheme_next_indices(iter, &start_idx, &end_idx)) {
        return NULL;
    }

    if (out_len != NULL) {
        *out_len = end_idx - start_idx;
    }
    return iter->cp + start_idx;
}

/*
 * Codepoint index of the start of the cluster containing *cp_pos*.  Steps back
 * to a certain cluster start (ASCII or a CONTROL, at most MAX_GRAPHEME_SCAN
 * away), then re-derives the boundaries forward.
 */
static size_t
cluster_start_index(const uint32_t *cp, size_t cp_count, size_t cp_pos)
{
    uint32_t target_cp;
    size_t safe_start;
    size_t cluster_start;
    unsigned state;
    size_t i;

    if (cp_count == 0 || cp_pos == 0) {
        return 0;
    }
    WCWIDTH_ASSERT(cp_pos < cp_count);
    target_cp = cp[cp_pos];

    /* GB3: CR x LF (LF after CR is part of the same cluster) */
    if (target_cp == 0x0A && cp[cp_pos - 1] == 0x0D) {
        return cp_pos - 1;
    }

    /* Fast path: ASCII (except LF) starts its own cluster */
    if (target_cp < 0x80) {
        if (0x20 <= target_cp) {
            uint32_t prev_cp_val = cp[cp_pos - 1];

            /* GB9b: a PREPEND belongs to this cluster, so the start is the
             * PREPEND's own cluster start.  GB4: DELETE is a control and
             * starts its own cluster. */
            if (prev_cp_val >= 0x80 && gcb_of(prev_cp_val) == GCB_PREPEND && target_cp != 0x7F) {
                return cluster_start_index(cp, cp_count, cp_pos - 1);
            }
        }
        return cp_pos;
    }

    /* Scan backward from cp_pos to find a safe starting point */
    safe_start = cp_pos;
    while (safe_start > 0) {
        uint32_t scp = cp[safe_start];
        if (0x20 <= scp && scp < 0x7F) {
            /* GB9b: include prepends before an ASCII base with extenders. */
            while (safe_start > 0 && gcb_of(cp[safe_start - 1]) == GCB_PREPEND) {
                safe_start--;
            }
            break;
        }
        if (gcb_of(scp) == GCB_CONTROL) { /* GB4 */
            break;
        }
        if (cp_pos - safe_start >= MAX_GRAPHEME_SCAN) {
            /* Bound exceeded without a certain start: fall back to the full scan
             * rather than verifying forward from a truncated one. */
            safe_start = 0;
            break;
        }
        safe_start--;
    }

    /* Verify forward to find the actual cluster boundary */
    cluster_start = safe_start;
    state = WCWIDTH_GRAPHEME_DFA_START;

    for (i = safe_start; i <= cp_pos; i++) {
        unsigned cls = wcwidth_grapheme_class(cp[i]);
        unsigned value = wcwidth_grapheme_transition(cls, state);

        state = value & WCWIDTH_GRAPHEME_DFA_STATE_MASK;
        if (value & WCWIDTH_GRAPHEME_DFA_BREAK_BIT) {
            cluster_start = i;
        }
    }

    return cluster_start;
}

/*
 * Codepoint index one past the end of the cluster containing *cp_pos*.  Needs
 * the cluster's own start, because GB12/13 pairing counts from there.
 */
static size_t
cluster_end_index(const uint32_t *cp, size_t cp_count, size_t cp_pos)
{
    size_t cluster_start;
    unsigned state;
    size_t i;

    WCWIDTH_ASSERT(cp_count > 0);
    WCWIDTH_ASSERT(cp_pos < cp_count);

    cluster_start = cluster_start_index(cp, cp_count, cp_pos);
    state = WCWIDTH_GRAPHEME_DFA_START;

    for (i = cluster_start; i < cp_count; i++) {
        unsigned cls = wcwidth_grapheme_class(cp[i]);
        unsigned value = wcwidth_grapheme_transition(cls, state);

        state = value & WCWIDTH_GRAPHEME_DFA_STATE_MASK;
        if (value & WCWIDTH_GRAPHEME_DFA_BREAK_BIT) {
            return i;
        }
    }

    return cp_count;
}

/*
 * Codepoint index covering byte *pos*; *before* selects the codepoint covering
 * byte pos - 1 instead, for the backward search.
 */
static size_t
byte_to_cp_index(const size_t *offsets, size_t cp_count, size_t pos, bool before)
{
    size_t result = 0;
    size_t i;

    for (i = 1; i < cp_count; i++) {
        if (before ? (offsets[i] >= pos) : (offsets[i] > pos)) {
            break;
        }
        result = i;
    }
    return result;
}

size_t
wcwidth_grapheme_boundary_before(const char *utf8, size_t len, size_t pos)
{
    uint32_t *cp = NULL;
    size_t *offsets = NULL;
    size_t cp_count = 0;
    size_t result;

    if (pos == 0 || len == 0) {
        return 0;
    }
    if (pos > len) {
        pos = len;
    }
    if (!predecode(utf8, len, &cp, &offsets, &cp_count)) {
        return 0;
    }
    WCWIDTH_ASSERT(cp_count > 0);

    result =
        offsets[cluster_start_index(cp, cp_count, byte_to_cp_index(offsets, cp_count, pos, true))];
    free(cp);
    free(offsets);
    return result;
}

size_t
wcwidth_grapheme_boundary_after(const char *utf8, size_t len, size_t pos)
{
    uint32_t *cp = NULL;
    size_t *offsets = NULL;
    size_t cp_count = 0;
    size_t end_idx;
    size_t result;

    if (len == 0) {
        return 0;
    }
    if (pos >= len) {
        return len;
    }
    if (!predecode(utf8, len, &cp, &offsets, &cp_count)) {
        return len;
    }
    WCWIDTH_ASSERT(cp_count > 0);

    end_idx = cluster_end_index(cp, cp_count, byte_to_cp_index(offsets, cp_count, pos, false));
    result = (end_idx < cp_count) ? offsets[end_idx] : len;
    free(cp);
    free(offsets);
    return result;
}

size_t
wcwidth_grapheme_boundary_before_u32(const uint32_t *codepoints, size_t n, size_t pos)
{
    if (codepoints == NULL || n == 0 || pos == 0) {
        return 0;
    }
    if (pos > n) {
        pos = n;
    }
    return cluster_start_index(codepoints, n, pos - 1);
}

size_t
wcwidth_grapheme_boundary_after_u32(const uint32_t *codepoints, size_t n, size_t pos)
{
    if (codepoints == NULL || n == 0) {
        return 0;
    }
    if (pos >= n) {
        return n;
    }
    return cluster_end_index(codepoints, n, pos);
}
