#include <locale.h>
#include <regex.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
#include <wctype.h>
#ifdef __APPLE__
#include <xlocale.h>
#endif

// One compiled script per CLI invocation. Only successful regcomp calls own
// resources. Execution state and empty RE reuse are managed by Blood.
typedef struct {
    regex_t re, folded;
    bool insensitive, has_folded, native;
#ifdef __APPLE__
    locale_t byte_locale;
    char word_op;
    bool backrefs, gnu, end_anchor;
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

// Darwin returns REG_ILLSEQ for an otherwise searchable line containing
// malformed UTF-8. In GNU mode an invalid byte is not a character (even
// '.' skips it). Try successive valid runs without inventing new anchors.
static int valid_runs(regex_t *re, const char *line, size_t len, size_t start,
                      size_t count, regmatch_t *match) {
    size_t from = start;
    for (;;) {
        mbstate_t state = {0};
        size_t to = from;
        while (to < len) {
            size_t width = mbrlen(line + to, len - to, &state);
            if (width > len - to) break;
            to += width ? width : 1;
        }
        int flags = REG_STARTEND | (from ? REG_NOTBOL : 0) | (to < len ? REG_NOTEOL : 0);
        match[0] = (regmatch_t){from, to};
        int result = regexec(re, line, count, match, flags);
        if (result != REG_NOMATCH || to == len) return result;
        from = to + 1;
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
        if (expr->native) continue;
        regfree(&expr->re);
        if (expr->has_folded) regfree(&expr->folded);
#ifdef __APPLE__
        if (expr->byte_locale) freelocale(expr->byte_locale);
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

int32_t bsed_rx_add(const char *src, size_t len, bool extended, bool insensitive, bool allow_fold,
                 bool bsd, bool gnu, bool multiline) {
    if (count >= capacity || !len || len == SIZE_MAX || memchr(src, 0, len)) return 1;
    char *pattern = malloc(len + 1);
    if (!pattern) return 8;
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
    expr->gnu = gnu;
    // Darwin TRE treats embedded NUL as the end of a string even with
    // REG_STARTEND. GNU's standalone end assertion uses the buffer length.
    expr->end_anchor = gnu && !multiline && len == 1 && pattern[0] == '$';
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
#ifdef __APPLE__
    // A malformed byte in a GNU regex is a literal byte, not an invalid
    // script. Fall back only for that expression, not the whole process.
    locale_t saved = NULL;
    if (gnu && status == REG_ILLSEQ) {
        locale_t bytes = newlocale(LC_CTYPE_MASK, "C", NULL);
        if (bytes) {
            // Darwin regcomp_l itself consults the thread locale for decoding.
            saved = uselocale(bytes);
            if (saved) status = regcomp(&expr->re, pattern, flags);
            if (status) {
                if (saved) uselocale(saved);
                saved = NULL;
                freelocale(bytes);
            } else {
                expr->byte_locale = bytes;
            }
        }
    }
#endif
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
    if (saved) uselocale(saved);
#endif
    free(pattern);
    // Map native regcomp errors without parsing a second, subtly different
    // regex dialect. These small codes are private to regex_error_message.
    switch (status) {
    case 0: return 0;
    case REG_ESUBREG: return 2;
    case REG_EBRACK: return 3;
    case REG_EPAREN: return 4;
    case REG_EBRACE: return 5;
    case REG_BADBR: return 6;
    case REG_ERANGE: return 7;
    case REG_ESPACE: return 8;
    case REG_BADRPT: return 9;
#ifdef REG_BADMAX
    case REG_BADMAX: return 10;
#endif
    case REG_EESCAPE: return 12;
    case REG_ECTYPE: return 14;
    default: return 1;
    }
}

// Preserve the shared RE numbering for a Blood-only matcher. Never pass
// one of these entries to regexec or regfree: there is no libc program.
bool bsed_rx_native(uint64_t captures) {
    if (count >= capacity || captures > 9) return false;
    table[count].native = true;
    table[count++].re.re_nsub = captures;
    return true;
}

bool bsed_rx_valid(uint64_t index, uint64_t group) {
    return index && index <= count && group <= table[index - 1].re.re_nsub;
}

// One pair per requested capture, starting with the whole match. Keep offsets
// absolute even on repeated searches: no terminating NUL or line copy needed.
static int32_t exec_expression(uint64_t index, bool fold, const char *line, size_t len, uint64_t start,
                     uint64_t *pairs, size_t slots) {
    size_t n = slots / 2;
    if (!n || n > 10 || !bsed_rx_valid(index, n - 1) || start > len ||
        (regoff_t)len < 0 || (size_t)(regoff_t)len != len) return -1;
    regmatch_t m[10];
    int flags = REG_STARTEND | (start ? REG_NOTBOL : 0);
    Expression *expr = &table[index - 1];
    if (expr->native) return -1;
    if (fold && !expr->insensitive && !expr->has_folded) return -1;
    regex_t *re = fold && expr->has_folded ? &expr->folded : &expr->re;
    bool found = false;
#ifdef __APPLE__
    // start > 0 only continues a substitution on the same immutable line.
    if (!start && wide) clear_wide();
    if (expr->end_anchor) {
        pairs[0] = pairs[1] = len;
        return 1;
    }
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
#ifdef __APPLE__
        if (status == REG_ILLSEQ && expr->gnu && MB_CUR_MAX > 1)
            status = valid_runs(re, line, len, start, n, trial);
#endif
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

int32_t bsed_rx_exec(uint64_t index, bool fold, const char *line, size_t len, uint64_t start,
                     uint64_t *pairs, size_t slots) {
#ifdef __APPLE__
    if (index && index <= count && table[index - 1].byte_locale) {
        locale_t saved = uselocale(table[index - 1].byte_locale);
        if (!saved) return -1;
        int32_t result = exec_expression(index, fold, line, len, start, pairs, slots);
        uselocale(saved);
        return result;
    }
#endif
    return exec_expression(index, fold, line, len, start, pairs, slots);
}

uint64_t bsed_rx_width(const char *src, size_t len) {
    mbstate_t state = {0};
    size_t width = mbrlen(src, len, &state);
    return width && width <= len ? width : 1;
}

uint32_t bsed_rx_change_case(uint32_t cp, bool upper) {
    return upper ? towupper(cp) : towlower(cp);
}
