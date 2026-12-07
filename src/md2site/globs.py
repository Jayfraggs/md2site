"""Linear-time, backtracking-free POSIX glob matcher for exclude and link_ignore."""

from __future__ import annotations

from dataclasses import dataclass

_EPSILON = 0
_LIT = 1
_NON_SLASH = 2
_ANY = 3
_CLASS = 4
_SLASH = 5


@dataclass(frozen=True)
class _NfaState:
    eps1: int = -1
    eps2: int = -1
    kind: int = _EPSILON
    char: str = ""
    char_set: frozenset[str] = frozenset()
    negate: bool = False
    out: int = -1


def _parse_char_class(inner: str) -> tuple[bool, frozenset[str]]:
    """Parse ``[abc]``, ``[a-z]``, ``[!a-z]``, or ``[^a-z]`` without regexes."""
    negate = False
    idx = 0
    if inner.startswith(("!", "^")):
        negate = True
        idx = 1
    chars: set[str] = set()
    n = len(inner)
    while idx < n:
        ch = inner[idx]
        if idx + 2 < n and inner[idx + 1] == "-":
            lo = ord(ch)
            hi = ord(inner[idx + 2])
            if lo <= hi:
                for cp in range(lo, hi + 1):
                    chars.add(chr(cp))
            else:
                chars.add(ch)
                chars.add("-")
                chars.add(inner[idx + 2])
            idx += 3
        else:
            chars.add(ch)
            idx += 1
    return negate, frozenset(chars)


@dataclass(frozen=True)
class CompiledGlob:
    """Compiled Thompson-NFA glob matcher with O(N) runtime and zero backtracking."""

    pattern: str
    start_mask: int
    accept_bit: int
    eps_closures: tuple[int, ...]
    states: tuple[_NfaState, ...]

    def match(self, text: str) -> bool:
        """Return True if the entire ``text`` matches this glob pattern."""
        mask = self.start_mask
        states = self.states
        closures = self.eps_closures

        for ch in text:
            if mask == 0:
                return False
            next_mask = 0
            cur = mask
            while cur:
                lsb = cur & -cur
                cur ^= lsb
                idx = lsb.bit_length() - 1
                st = states[idx]
                kind = st.kind
                matched = False
                if kind == _LIT:
                    matched = ch == st.char
                elif kind == _SLASH:
                    matched = ch == "/"
                elif kind == _NON_SLASH:
                    matched = ch != "/"
                elif kind == _ANY:
                    matched = True
                elif kind == _CLASS:
                    in_set = ch in st.char_set
                    matched = (not in_set) if st.negate else in_set
                if matched and st.out != -1:
                    next_mask |= closures[st.out]
            mask = next_mask

        return (mask & self.accept_bit) != 0


def compile_glob(pattern: str) -> CompiledGlob:
    """Compile a POSIX glob pattern supporting ``**``, ``*``, ``?``, and ``[...]``."""
    # Tokenize into deduplicated linear atoms first so repeated **/**/**/ pumps collapse cleanly.
    atoms: list[tuple[str, str]] = []
    i = 0
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                if i + 2 < n and pattern[i + 2] == "/":
                    if not (atoms and atoms[-1][0] == "any_slash"):
                        atoms.append(("any_slash", ""))
                    i += 3
                else:
                    if not (atoms and atoms[-1][0] == "any"):
                        atoms.append(("any", ""))
                    i += 2
            else:
                if not (atoms and atoms[-1][0] == "star"):
                    atoms.append(("star", ""))
                i += 1
        elif ch == "?":
            atoms.append(("qmark", ""))
            i += 1
        elif ch == "[":
            end = pattern.find("]", i + 1)
            if end == -1:
                atoms.append(("lit", ch))
                i += 1
            else:
                atoms.append(("class", pattern[i + 1 : end]))
                i = end + 1
        else:
            atoms.append(("lit", ch))
            i += 1

    # Build states using mutable list then freeze tuples
    builder: list[list[object]] = []

    def _new_state() -> int:
        builder.append([-1, -1, _EPSILON, "", frozenset(), False, -1])
        return len(builder) - 1

    start = _new_state()
    cur = start
    for atom_kind, atom_val in atoms:
        if atom_kind == "lit":
            nxt = _new_state()
            builder[cur][2] = _LIT
            builder[cur][3] = atom_val
            builder[cur][6] = nxt
            cur = nxt
        elif atom_kind == "qmark":
            nxt = _new_state()
            builder[cur][2] = _NON_SLASH
            builder[cur][6] = nxt
            cur = nxt
        elif atom_kind == "class":
            neg, cset = _parse_char_class(atom_val)
            nxt = _new_state()
            builder[cur][2] = _CLASS
            builder[cur][4] = cset
            builder[cur][5] = neg
            builder[cur][6] = nxt
            cur = nxt
        elif atom_kind == "star":
            nxt = _new_state()
            loop = _new_state()
            builder[cur][0] = loop
            builder[cur][1] = nxt
            builder[loop][2] = _NON_SLASH
            builder[loop][6] = cur
            cur = nxt
        elif atom_kind == "any":
            nxt = _new_state()
            loop = _new_state()
            builder[cur][0] = loop
            builder[cur][1] = nxt
            builder[loop][2] = _ANY
            builder[loop][6] = cur
            cur = nxt
        elif atom_kind == "any_slash":
            # Matches "" OR ".+/" cleanly without ambiguity or backtracking.
            nxt = _new_state()
            loop = _new_state()
            consume_any = _new_state()
            slash_check = _new_state()
            builder[cur][0] = nxt
            builder[cur][1] = loop
            builder[loop][0] = consume_any
            builder[loop][1] = slash_check
            builder[consume_any][2] = _ANY
            builder[consume_any][6] = loop
            builder[slash_check][2] = _SLASH
            builder[slash_check][6] = nxt
            cur = nxt

    accept = cur
    frozen_states = tuple(
        _NfaState(
            eps1=int(s[0]),  # type: ignore[arg-type]
            eps2=int(s[1]),  # type: ignore[arg-type]
            kind=int(s[2]),  # type: ignore[arg-type]
            char=str(s[3]),
            char_set=s[4],  # type: ignore[arg-type]
            negate=bool(s[5]),
            out=int(s[6]),  # type: ignore[arg-type]
        )
        for s in builder
    )

    num_states = len(frozen_states)
    closures: list[int] = [0] * num_states
    for s_idx in range(num_states):
        visited = 1 << s_idx
        stack = [s_idx]
        while stack:
            node = stack.pop()
            st = frozen_states[node]
            for nxt in (st.eps1, st.eps2):
                if nxt != -1 and not (visited & (1 << nxt)):
                    visited |= 1 << nxt
                    stack.append(nxt)
        closures[s_idx] = visited

    return CompiledGlob(
        pattern=pattern,
        start_mask=closures[start],
        accept_bit=1 << accept,
        eps_closures=tuple(closures),
        states=frozen_states,
    )
