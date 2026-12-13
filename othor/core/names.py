# SPDX-License-Identifier: Apache-2.0
"""Names people type (their own, their company's) are shown in pages and in emails: in an email a
mail app turns text that looks like a web address into a link, so a name could carry a link to
another site into an invitation or a sign-in code (security report, 2 Dec 2026). A name may not
look like a web address or an email address.

Sign-up spam relay (#375, 12 Dec 2026): a bot can type a spam line as a name and someone else's
address as the email, so whatever the form puts in an email to an unconfirmed address reaches a
stranger. `name_problem` is the one check wherever a person's or a company's name is saved: no web
or email address, at most 80 characters, no emoji or pictographs."""

from __future__ import annotations

import re

NOT_A_LINK = "Use a name, not a web address."

# common endings of web addresses; a full stop alone ("Indigo Thread Co.", "J. P. Rao") is fine
_ENDINGS = (
    "com|net|org|io|ai|co|in|ae|sa|kw|qa|om|bh|uk|us|eu|de|fr|ru|cn|hk|sg|me|app|dev|xyz|info|"
    "biz|online|site|shop|store|link|click|top|live|pro|tech|cloud|page|ly|to|gl|gg|tv|cc"
)
_LINK = re.compile(rf"(://|\bwww\.|[<>@]|\b[a-z0-9-]+\.(?:{_ENDINGS})(?![a-z0-9]))", re.IGNORECASE)


def looks_like_link(text: str) -> bool:
    """True when the text holds a web address, an email address or markup."""
    return bool(_LINK.search(text or ""))


NAME_LIMIT = 80
TOO_LONG = f"Use {NAME_LIMIT} characters or fewer."
NO_SYMBOLS = "Use letters and numbers, not emoji or symbols."

# emoji, pictographs, dingbats, arrows-and-symbols blocks, the emoji joiners and selectors
_PICTO = re.compile(
    "[\U0001f000-\U0001faff\U0001fc00-\U0001ffff\u2190-\u21ff\u2300-\u23ff\u2460-\u27bf"
    "\u2900-\u2bff\u3297\u3299\ufe0f\u200d\u20e3]"
)


def name_problem(text: str) -> str | None:
    """Why a typed name can't be saved, or None: a web or email address, over 80 characters, or
    emoji and pictographs (#375)."""
    t = text or ""
    if looks_like_link(t):
        return NOT_A_LINK
    if len(t) > NAME_LIMIT:
        return TOO_LONG
    if _PICTO.search(t):
        return NO_SYMBOLS
    return None
