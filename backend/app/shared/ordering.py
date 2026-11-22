"""Fractional indexing for list/kanban order: a key strictly between two neighbours can always
be generated without renumbering other rows. Keys are base-62 strings compared bytewise
(Postgres columns using them must be COLLATE "C") and never end with the zero digit."""

DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_ZERO = DIGITS[0]


def _midpoint(a: str, b: str | None) -> str:
    if b is not None:
        n = 0
        while n < len(b) and (a[n] if n < len(a) else _ZERO) == b[n]:
            n += 1
        if n > 0:
            return b[:n] + _midpoint(a[n:], b[n:])
    digit_a = DIGITS.index(a[0]) if a else 0
    digit_b = DIGITS.index(b[0]) if b is not None else len(DIGITS)
    if digit_b - digit_a > 1:
        return DIGITS[(digit_a + digit_b) // 2]
    if b is not None and len(b) > 1:
        return b[0]
    return DIGITS[digit_a] + _midpoint(a[1:], None)


def _valid(key: str) -> bool:
    return bool(key) and not key.endswith(_ZERO) and all(c in DIGITS for c in key)


def key_between(lower: str | None, upper: str | None) -> str:
    """A key k with lower < k < upper. None means unbounded on that side."""
    for key in (lower, upper):
        if key is not None and not _valid(key):
            raise ValueError(f"invalid order key: {key!r}")
    if lower is not None and upper is not None and lower >= upper:
        raise ValueError(f"lower {lower!r} must sort before upper {upper!r}")
    return _midpoint(lower or "", upper)
