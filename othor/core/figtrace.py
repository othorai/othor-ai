# SPDX-License-Identifier: Apache-2.0
"""Stored words keep their figures as tokens (0.48 F3, "One figure, one place", owner 4 Dec 2026).

A brief issue, a finding's words and the like are stored as text. Before 0.48 a figure in that
text was frozen in the formatter of its night: a fix to the formatter never reached words already
stored (the Weekly Digest's "290%" for a ratio of 2.9). From figure style 10 the run keeps, beside
each stored text that holds a figure, the same text with every figure as a token
(`{fig:goal_words.1}`) and what each token is (`figs`: the formatter that wrote it and its raw
arguments: value, unit, kind). A page, the email, the PDF and the chat fill the tokens again at
display, through the one formatter as it is today (`fill`), so a stored sentence always shows its
figures the way every page writes them now.

Words that carry meaning (a status, a direction, where a number sits against its usual range) are
written by `values.word(key)` and kept as `{word:key}` tokens the same way.

How tokens are found, without touching every sentence builder: while the run writes its words
(`recording()`), each formatter registered with `@recorded` notes what it wrote and from what (the
outermost call only: `goal_words` is one token, not its two figures). A stored text is then
tokenised by finding those written figures in it (`tokenise`). Nothing is guessed: a figure that
two different calls wrote alike is left as text; a text whose tokens don't give back exactly the
stored text under the night's own style keeps no tokens. The stored text itself never changes,
so a run's bytes are still its own (rule 2), and a reader that knows nothing of tokens reads it as
before.

Pure and in the bottom layer: no imports from the rest of Othor AI (the formatters register
themselves).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from functools import wraps
from typing import Any, TypeVar

F = TypeVar("F", bound=Callable[..., str])

RENDERERS: dict[str, Callable[..., str]] = {}
WORDS: dict[str, str] = {}  # a meaning word's key -> its words today (`values.word`)
TOKEN = re.compile(r"\{(fig|word):([A-Za-z0-9_.\-]+)\}")
_AMBIGUOUS: dict[str, Any] = {"kind": "?"}
# the keys of a stored body whose strings hold no figure to keep (a chart's own spec, the checks)
SKIP = frozenset({"chart", "charts", "figs", "tokens", "checks", "prose", "spec"})


class Rec:
    """What the formatters wrote while recording: each written text and the call that wrote it."""

    def __init__(self) -> None:
        self.seen: dict[str, dict[str, Any]] = {}
        self.depth = 0

    def note(self, written: str, spec: dict[str, Any]) -> None:
        if not written or not written.strip():
            return
        got = self.seen.get(written)
        if got is None:
            self.seen[written] = spec
        elif got is not _AMBIGUOUS and got != spec:
            self.seen[written] = _AMBIGUOUS  # two calls wrote it alike: kept as text


_REC: ContextVar[Rec | None] = ContextVar("othor_figtrace", default=None)


@contextmanager
def recording() -> Iterator[Rec]:
    """Note what the formatters write; an outer recording sees it too."""
    outer = _REC.get()
    rec = Rec()
    token = _REC.set(rec)
    try:
        yield rec
    finally:
        _REC.reset(token)
        if outer is not None:
            for written, spec in rec.seen.items():
                outer.note(written, spec)


def prime(rec: Rec, tokens: dict[str, Any] | None) -> None:
    """Note the figures of words written earlier (a finding's `tokens`), so a text that repeats
    them (a brief's item) keeps them as tokens too."""
    for spec in ((tokens or {}).get("figs") or {}).values():
        rec.note(str(spec.get("text") or ""), _call(spec))


def _call(spec: dict[str, Any]) -> dict[str, Any]:
    return {"kind": spec.get("kind"), "args": spec.get("args") or [], "kw": spec.get("kw") or {}}


# Figure style 15 (owner, 7 Dec 2026): a float or a Decimal argument is kept rounded to the six
# places a night stores a result in (detectors.base.STAT_PLACES), its trailing zeros dropped, so
# one figure is one call whichever way it came: the chart's float '11200607.36341' and the stored
# '11200607.363410' were two calls on macOS, and a figure both wrote stayed text (CI, PR #331).
# Off (style 14 and before): as written, so a sealed run's tokens replay byte for byte. Set by
# `values.figure_style`.
_SIX_PLACES: ContextVar[bool] = ContextVar("figtrace_six_places", default=True)
_SIX = Decimal("0.000001")


@contextmanager
def six_places(on: bool) -> Iterator[None]:
    token = _SIX_PLACES.set(on)
    try:
        yield
    finally:
        _SIX_PLACES.reset(token)


def _number(v: Decimal | float) -> str:
    if not _SIX_PLACES.get():
        return str(v)
    try:
        d = Decimal(str(v))
        if not d.is_finite():
            return str(v)
        # at six places, its zeros after the point dropped: one spelling per figure
        out = f"{d.quantize(_SIX).normalize():f}"
        return "0" if out == "-0" else out
    except ArithmeticError:  # too long to hold at six places: as written
        return str(v)


def _enc(v: Any) -> Any:
    if isinstance(v, bool) or v is None or isinstance(v, (int, str)):
        return v
    if isinstance(v, (Decimal, float)):
        return {"d": _number(v)}
    if isinstance(v, (list, tuple)):
        return [_enc(x) for x in v]
    raise TypeError(type(v).__name__)


def _dec(v: Any) -> Any:
    if isinstance(v, dict) and set(v) == {"d"}:
        return Decimal(str(v["d"]))
    if isinstance(v, list):
        return tuple(_dec(x) for x in v)
    return v


def recorded(name: str) -> Callable[[F], F]:
    """Register a formatter: while recording, the outermost call notes what it wrote."""

    def deco(fn: F) -> F:
        @wraps(fn)
        def inner(*args: Any, **kw: Any) -> str:
            rec = _REC.get()
            if rec is None:
                return fn(*args, **kw)
            rec.depth += 1
            try:
                out = fn(*args, **kw)
            finally:
                rec.depth -= 1
            if rec.depth == 0 and isinstance(out, str):
                try:
                    spec = {"kind": name, "args": _enc(list(args)), "kw": _enc_kw(kw)}
                except TypeError:
                    return out  # an argument that can't be kept: the text stays as text
                rec.note(out, spec)
            return out

        RENDERERS[name] = fn
        return inner  # type: ignore[return-value]

    return deco


def _enc_kw(kw: dict[str, Any]) -> dict[str, Any]:
    return {k: _enc(v) for k, v in sorted(kw.items())}


def render(spec: dict[str, Any]) -> str:
    """One token's figure (or meaning word) written by today's formatter."""
    kind = str(spec.get("kind"))
    if kind == "word":
        key = str((spec.get("args") or [""])[0])
        return WORDS.get(key, str(spec.get("text") or ""))
    fn = RENDERERS[kind]
    args = [_dec(a) for a in spec.get("args") or []]
    kw = {k: _dec(v) for k, v in (spec.get("kw") or {}).items()}
    return fn(*args, **kw)


def fill(tpl: str, figs: dict[str, dict[str, Any]]) -> str:
    """A tokenised text with each token written again; a token it doesn't know stays as is.
    Nothing is recorded while it writes (a figure written again is not a new one)."""
    token = _REC.set(None)
    try:
        return TOKEN.sub(lambda m: _one(m, figs), tpl)
    finally:
        _REC.reset(token)


def _one(m: re.Match[str], figs: dict[str, dict[str, Any]]) -> str:
    spec = figs.get(m.group(0))
    if spec is None:
        return m.group(0)
    try:
        return render(spec)
    except Exception:  # a formatter that no longer takes these arguments: its stored text
        return str(spec.get("text") or m.group(0))


_BARE = re.compile(r"[\d,]+")


def _pattern(snippets: list[str]) -> re.Pattern[str] | None:
    if not snippets:
        return None
    alts = "|".join(re.escape(s) for s in sorted(snippets, key=lambda s: (-len(s), s)))
    return re.compile(rf"(?<![0-9A-Za-z.,₹$])(?:{alts})(?![0-9A-Za-z%×])(?![.,]\d)")


class Tokens:
    """One stored body's tokens: `figs` (token -> what it is) and the tokenised text of each
    string that holds one, by its place in the body (`at`)."""

    def __init__(self, rec: Rec) -> None:
        self.rec = rec
        usable = [
            s
            for s, spec in rec.seen.items()
            if spec is not _AMBIGUOUS and not _BARE.fullmatch(s) and "{" not in s
        ]
        self.pattern = _pattern(usable)
        self.figs: dict[str, dict[str, Any]] = {}
        self._names: dict[str, str] = {}
        self._count: dict[str, int] = {}
        self.at: list[list[Any]] = []

    def _token(self, written: str) -> str:
        got = self._names.get(written)
        if got is not None:
            return got
        spec = self.rec.seen[written]
        if spec["kind"] == "word":
            name = f"{{word:{spec['args'][0]}}}"
        else:
            n = self._count.get(spec["kind"], 0) + 1
            self._count[spec["kind"]] = n
            name = f"{{fig:{str(spec['kind']).rsplit('.', 1)[-1]}.{n}}}"
        self._names[written] = name
        self.figs[name] = {**spec, "text": written, **_plain(spec)}
        return name

    def text(self, s: str) -> str | None:
        """The text with its figures as tokens, or None (none in it, or not exactly the text)."""
        if self.pattern is None or "{fig:" in s or "{word:" in s:
            return None
        found = list(self.pattern.finditer(s))
        if not found:
            return None
        before = (dict(self.figs), dict(self._names), dict(self._count))
        out, last = [], 0
        for m in found:
            out.append(s[last : m.start()])
            out.append(self._token(m.group(0)))
            last = m.end()
        out.append(s[last:])
        tpl = "".join(out)
        if fill(tpl, self.figs) != s:  # nothing guessed: the tokens give back the text exactly
            self.figs, self._names, self._count = before
            return None
        return tpl

    def walk(self, x: Any, at: tuple[Any, ...] = ()) -> None:
        if isinstance(x, str):
            tpl = self.text(x)
            if tpl is not None:
                self.at.append([list(at), tpl])
        elif isinstance(x, dict):
            for k, v in x.items():
                if k not in SKIP:
                    self.walk(v, (*at, k))
        elif isinstance(x, list):
            for i, v in enumerate(x):
                self.walk(v, (*at, i))


def _plain(spec: dict[str, Any]) -> dict[str, Any]:
    """The token's value, unit and kind in plain fields (provenance, a reader of the stored row):
    the formatter's own arguments stay in `args` and `kw`."""
    args = list(spec.get("args") or [])
    if spec["kind"] == "word":
        return {"key": args[0] if args else ""}
    if spec["kind"] in ("values.indicator_text", "values.watch_text"):
        return {"value": args[0] if args else None, "unit": args[2] if len(args) > 2 else None}
    if spec["kind"] == "sweep_text.money":
        return {"value": args[0] if args else None, "unit": "inr"}
    return {"value": args[1] if len(args) > 1 else None, "unit": args[0] if args else None}


def tokenise(body: dict[str, Any], rec: Rec) -> dict[str, Any] | None:
    """{"figs": …, "at": [[place, text with tokens], …]} for a stored body, or None (no figure)."""
    t = Tokens(rec)
    t.walk(body)
    if not t.at:
        return None
    return {"figs": t.figs, "at": t.at}


def _get(x: Any, at: list[Any]) -> Any:
    for k in at:
        in_dict = isinstance(x, dict) and isinstance(k, str) and k in x
        in_list = isinstance(x, list) and isinstance(k, int) and 0 <= k < len(x)
        if not (in_dict or in_list):
            return _MISSING
        x = x[k]
    return x


_MISSING = object()


def _set(x: Any, at: list[Any], v: str) -> None:
    for k in at[:-1]:
        x = x[k]
    x[at[-1]] = v


def shown(body: dict[str, Any], key: str = "tokens", *, unless_changed: Any = None) -> None:
    """Fill a stored body's tokens in place (a copy the caller owns), each figure as today's
    formatter writes it. `unless_changed`: the stored body; a string a later step already wrote
    again (it differs from the stored one) is left as that step wrote it."""
    got = body.get(key)
    if not isinstance(got, dict):
        return
    figs = got.get("figs") or {}
    for place, tpl in got.get("at") or []:
        now = _get(body, place)
        if not isinstance(now, str):
            continue
        if unless_changed is not None and _get(unless_changed, place) != now:
            continue
        _set(body, place, fill(str(tpl), figs))
