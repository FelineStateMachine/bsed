#include <locale.h>
#include <regex.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
#include <wctype.h>

// One compiled script per CLI invocation. Only successful regcomp calls own
// resources. Execution state and empty RE reuse are managed by Blood.
typedef struct {
    regex_t re, folded;
    bool insensitive, has_folded;
#ifdef __APPLE__
    char word_op;
    bool backrefs;
    struct Variant *variants;
#endif
} Expression;
static Expression *table;
static size_t capacity, count;

#ifdef __APPLE__
// REG_STARTEND hides the preceding character from TRE on each global
// match. Evaluate standalone GNU word assertions against the whole line.
static size_t word_char(const char *p, size_t left, bool *word) {
    wchar_t c;
    mbstate_t state = {0};
    size_t width = mbrtowc(&c, p, left, &state);
    *word = width <= left && (c == '_' || iswalnum(c));
    return width && width <= left ? width : 1;
}

static int word_assertion(char op, const char *line, size_t len, size_t start, uint64_t *pairs) {
    bool before = false;
    if (start) {
        size_t prev = start - 1;
        while (prev && start - prev < (size_t)MB_CUR_MAX && (line[prev] & 0xc0) == 0x80) --prev;
        if (word_char(line + prev, start - prev, &before) != start - prev) before = false;
    }
    for (size_t pos = start;;) {
        bool after = false;
        size_t width = pos < len ? word_char(line + pos, len - pos, &after) : 0;
        if ((op == 'b' && before != after) || (op == 'B' && before == after) ||
            (op == '<' && !before && after) || (op == '>' && before && !after)) {
            pairs[0] = pairs[1] = pos;
            return 1;
        }
        if (!width) return 0;
        pos += width;
        before = after;
    }
}

// Darwin TRE may discard all but the first nullable branch of an ERE
// alternation when it merges assertions. Keep the original for tie-breaking
// and try subsets without start/end assertions. Disabling an assertion by
// replacing it with an impossible consuming atom cannot add a false match.
// Noncapturing groups preserve the subexpression numbers in every version.
typedef struct Variant {
    regex_t re;
    bool folded;
    struct Variant *next;
} Variant;

static bool add_variants(Expression *expr, const char *pattern, size_t len, int flags) {
    if (!(flags & REG_EXTENDED) || !strchr(pattern, '|') || !strpbrk(pattern, "^$"))
        return true;
    const char never[] = "(?:.^)";
    if (len > SIZE_MAX / sizeof(never)) return false;
    char *alt = malloc(len * sizeof(never));
    if (!alt) return false;
    for (unsigned mask = 1; mask <= 3; ++mask) {
        char *out = alt;
        unsigned disabled = 0;
        bool choice = false;
        for (size_t i = 0; i < len; ++i) {
            char ch = pattern[i];
            if (ch == '\\' && i + 1 < len) {
                *out++ = ch;
                *out++ = pattern[++i];
            } else if (ch == '[') {
                size_t begin = i++;
                if (pattern[i] == '^') ++i;
                if (pattern[i] == ']') ++i;
                while (i < len && pattern[i] != ']') {
                    if (pattern[i] == '[' && i + 1 < len && strchr(".:=", pattern[i+1])) {
                        char mark = pattern[++i];
                        while (i + 1 < len && !(pattern[i] == mark && pattern[i+1] == ']')) ++i;
                        if (i + 1 < len) ++i;
                    }
                    ++i;
                }
                if (i >= len) { free(alt); return true; }
                memcpy(out, pattern + begin, i + 1 - begin);
                out += i + 1 - begin;
            } else {
                if (ch == '|') choice = true;
                unsigned bit = ch == '^' ? 1 : ch == '$' ? 2 : 0;
                if (mask & bit) {
                    disabled |= bit;
                    memcpy(out, never, sizeof(never)-1);
                    out += sizeof(never)-1;
                } else *out++ = ch;
            }
        }
        if (!choice) break;
        if (disabled != mask) continue;
        *out = 0;
        Variant *v = malloc(sizeof(*v));
        if (!v || regcomp(&v->re, alt, flags)) {
            free(v);
            free(alt);
            return false;
        }
        v->folded = flags & REG_ICASE;
        v->next = expr->variants;
        expr->variants = v;
    }
    free(alt);
    return true;
}

// Darwin's byte-string matcher can miss a repeated UTF-8 character or
// report REG_ILLSEQ on valid input when the RE contains a backreference.
// Decode once per search sequence, not once per match of a global s///.
static wchar_t *wide;
static size_t *offsets, chars, cursor;

static void clear_wide(void) {
    free(wide);
    free(offsets);
    wide = NULL;
    offsets = NULL;
    chars = cursor = 0;
}

static int wide_exec(regex_t *re, const char *line, size_t len, size_t start,
                     size_t n, regmatch_t *m, bool fold) {
    if (!wide) {
        if (len >= SIZE_MAX / sizeof(*offsets) || len >= SIZE_MAX / sizeof(*wide))
            return REG_ESPACE;
        wide = malloc((len + 1) * sizeof(*wide));
        offsets = malloc((len + 1) * sizeof(*offsets));
        if (!wide || !offsets) {
            clear_wide();
            return REG_ESPACE;
        }
        mbstate_t state = {0};
        for (size_t pos = 0; pos < len;) {
            size_t width = mbrtowc(&wide[chars], line + pos, len - pos, &state);
            if (width > len - pos && MB_CUR_MAX == 1) {
                wide[chars] = (unsigned char)line[pos];
                width = 1;
            }
            if (width > len - pos) {
                clear_wide();
                return REG_ILLSEQ;
            }
            // TRE applies REG_ICASE to literals and classes but compares
            // backreferences verbatim. Fold the subject too; return original bytes.
            if (fold) wide[chars] = towlower(wide[chars]);
            offsets[chars++] = pos;
            pos += width ? width : 1;
        }
        offsets[chars] = len;
        wide[chars] = 0;
    }
    while (cursor < chars && offsets[cursor] < start) ++cursor;
    if (offsets[cursor] != start) return REG_ILLSEQ;
    int status = regwnexec(re, wide + cursor, chars - cursor, n, m, start ? REG_NOTBOL : 0);
    if (status) return status;
    for (size_t i = 0; i < n; ++i) {
        if (m[i].rm_so == -1) continue;
        if (m[i].rm_so < 0 || m[i].rm_eo < m[i].rm_so ||
            (size_t)m[i].rm_eo > chars - cursor) return REG_INVARG;
        m[i].rm_so = offsets[cursor + m[i].rm_so];
        m[i].rm_eo = offsets[cursor + m[i].rm_eo];
    }
    return 0;
}
#endif

void bsed_rx_init_locale(void) {
    setlocale(LC_ALL, "");
}

void bsed_rx_free(void) {
#ifdef __APPLE__
    clear_wide();
#endif
    while (count) {
        Expression *expr = &table[--count];
        regfree(&expr->re);
        if (expr->has_folded) regfree(&expr->folded);
#ifdef __APPLE__
        while (expr->variants) {
            Variant *v = expr->variants;
            expr->variants = v->next;
            regfree(&v->re);
            free(v);
        }
#endif
    }
    free(table);
    table = NULL;
    capacity = 0;
}

bool bsed_rx_prepare(uint64_t n) {
    bsed_rx_free();
    if (!n) return true;
    if (n > SIZE_MAX / sizeof(*table)) return false;
    table = calloc(n, sizeof(*table));
    if (!table) return false;
    capacity = n;
    return true;
}

bool bsed_rx_add(const char *src, size_t len, bool extended, bool insensitive, bool allow_fold,
                 bool bsd, bool gnu, bool multiline) {
    if (count >= capacity || !len || len == SIZE_MAX || memchr(src, 0, len)) return false;
    char *pattern = malloc(len + 1);
    if (!pattern) return false;
    memcpy(pattern, src, len);
    pattern[len] = 0;
    // LF inside pattern space is ordinary unless GNU M was requested.
    int flags = (extended ? REG_EXTENDED : 0) | (insensitive ? REG_ICASE : 0);
    if (multiline) flags |= REG_NEWLINE;
#ifdef REG_ENHANCED
    // Darwin otherwise takes ERE backreferences and BRE \+ etc. literally.
    if (!bsd) flags |= REG_ENHANCED;
#else
    (void)bsd;
#endif
    Expression *expr = &table[count];
#ifdef __APPLE__
    if (gnu && len == 2 && pattern[0] == '\\' && strchr("bB<>", pattern[1]))
        expr->word_op = pattern[1];
    // A bracket expression can give a false positive; either matcher works there.
    if (MB_CUR_MAX > 1 || insensitive || allow_fold) {
        for (size_t i = 0; i + 1 < len; ++i) {
            if (pattern[i] != '\\') continue;
            ++i;
            if (pattern[i] >= '1' && pattern[i] <= '9') {
                expr->backrefs = true;
                break;
            }
        }
    }
#else
    (void)gnu;
#endif
    int status = regcomp(&expr->re, pattern, flags);
    if (!status) {
        expr->insensitive = insensitive;
        count++;
        // Only scripts with s//.../i need a second form of earlier REs.
        if (allow_fold && !insensitive) {
            status = regcomp(&expr->folded, pattern, flags | REG_ICASE);
            expr->has_folded = !status;
        }
    }
#ifdef __APPLE__
    if (!bsd && !status && !add_variants(expr, pattern, len, flags)) status = REG_ESPACE;
    if (!bsd && !status && expr->has_folded && !add_variants(expr, pattern, len, flags | REG_ICASE))
        status = REG_ESPACE;
#endif
    free(pattern);
    return !status;
}

bool bsed_rx_valid(uint64_t index, uint64_t group) {
    return index && index <= count && group <= table[index - 1].re.re_nsub;
}

// One pair per requested capture, starting with the whole match. Keep offsets
// absolute even on repeated searches: no terminating NUL or line copy needed.
int32_t bsed_rx_exec(uint64_t index, bool fold, const char *line, size_t len, uint64_t start,
                     uint64_t *pairs, size_t slots) {
    size_t n = slots / 2;
    if (!n || n > 10 || !bsed_rx_valid(index, n - 1) || start > len ||
        (regoff_t)len < 0 || (size_t)(regoff_t)len != len) return -1;
    regmatch_t m[10];
    int flags = REG_STARTEND | (start ? REG_NOTBOL : 0);
    Expression *expr = &table[index - 1];
    if (fold && !expr->insensitive && !expr->has_folded) return -1;
    regex_t *re = fold && expr->has_folded ? &expr->folded : &expr->re;
    bool found = false;
#ifdef __APPLE__
    // start > 0 only continues a substitution on the same immutable line.
    if (!start && wide) clear_wide();
    if (expr->word_op) return word_assertion(expr->word_op, line, len, start, pairs);
    bool insensitive = fold || expr->insensitive;
    Variant *variant = expr->variants;
#endif
    do {
        regmatch_t trial[10] = {{start, len}};
        int status;
#ifdef __APPLE__
        if (expr->backrefs && (MB_CUR_MAX > 1 || insensitive))
            status = wide_exec(re, line, len, start, n, trial, insensitive);
        else
#endif
            status = regexec(re, len ? line : "", n, trial, flags);
        if (status && status != REG_NOMATCH) return -1;
        if (!status && (!found || trial[0].rm_so < m[0].rm_so ||
            (trial[0].rm_so == m[0].rm_so && trial[0].rm_eo > m[0].rm_eo))) {
            memcpy(m, trial, n * sizeof(*m));
            found = true;
        }
        re = NULL;
#ifdef __APPLE__
        while (variant && !re) {
            if (variant->folded == insensitive) re = &variant->re;
            variant = variant->next;
        }
#endif
    } while (re);
    if (!found) return 0;
    for (size_t i = 0; i < n; ++i) {
        // A nonparticipating group expands to the empty string.
        if (i && m[i].rm_so == -1) {
            pairs[2*i] = pairs[2*i + 1] = 0;
            continue;
        }
        if (m[i].rm_so < (regoff_t)start || m[i].rm_eo < m[i].rm_so ||
            m[i].rm_eo > (regoff_t)len) return -1;
        pairs[2*i] = m[i].rm_so;
        pairs[2*i + 1] = m[i].rm_eo;
    }
    return 1;
}

uint64_t bsed_rx_width(const char *src, size_t len) {
    mbstate_t state = {0};
    size_t width = mbrlen(src, len, &state);
    return width && width <= len ? width : 1;
}

uint32_t bsed_rx_change_case(uint32_t cp, bool upper) {
    return upper ? towupper(cp) : towlower(cp);
}
