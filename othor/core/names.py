# SPDX-License-Identifier: Apache-2.0
"""Names people type (their own, their company's) are shown in pages and in emails: in an email a
mail app turns text that looks like a web address into a link, so a name could carry a link to
another site into an invitation or a sign-in code (security report, 2 Dec 2026). A name may not
look like a web address or an email address."""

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
