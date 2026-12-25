"""How a stored title is searched for a term typed (plan M4v A4): both in one spelling, so that a title kept
as its file spelt it - letters decomposed, a word parted by a soft hyphen, a space that does not break - is
found by who types it plainly. Without this nothing would say why it is not.

The rule is the one a term is cleaned by as it comes in (app/api/source_register.py, ``SearchText``): every
space a plain one, no sign that shows nothing, composed (NFC). It is asked of both sides in SQL, as titles are
stored as they came, a frozen document's for good. Almost every title is in one spelling already, which
``_AS_IT_IS`` tells for a fraction of the cost: the others alone are rewritten.
"""

# signs as a regular expression's class lists them, for PostgreSQL's and Python's alike
# (tests/db/test_searched.py holds them against the rule for a term)
_SPACES = r"\u0009-\u000D\u001C-\u001F\u0085\u00A0\u1680\u2000-\u200A\u2028-\u2029\u202F\u205F\u3000"
_UNSEEN = (
    r"\u0001-\u0008\u000E-\u001B\u007F-\u0084\u0086-\u009F\u00AD\u034F\u0600-\u0605\u061C\u06DD\u070F"
    r"\u0890-\u0891\u08E2\u115F-\u1160\u17B4-\u17B5\u180B-\u180F\u200B-\u200F\u202A-\u202E\u2060-\u2064"
    r"\u2066-\u206F\u2800\u3164\uFE00-\uFE0F\uFEFF\uFFA0\uFFF9-\uFFFB\U000110BD\U000110CD"
    r"\U00013430-\U0001343F\U0001BCA0-\U0001BCA3\U0001D173-\U0001D17A\U000E0001\U000E0020-\U000E007F"
    r"\U000E0100-\U000E01EF"
)
# visible, composed, and nothing that composes with the sign before it: ASCII, Latin, dashes, quotation marks
_AS_IT_IS = r" -~\u00A1-\u00AC\u00AE-\u017F\u2010-\u2027\u2030-\u203A\u20AC"


def one_spelling(text: str) -> str:
    """The SQL text expression ``text`` in the one spelling searches compare."""
    plain = f"regexp_replace({text}, '[{_SPACES}]', ' ', 'g')"
    return (
        f"(CASE WHEN {text} !~ '[^{_AS_IT_IS}]' THEN {text}"
        f" ELSE normalize(regexp_replace({plain}, '[{_UNSEEN}]', '', 'g')) END)"
    )


def holds(column: str) -> str:
    """Whether ``column`` holds what the query binds as ``pattern`` (``like_pattern``), in either case."""
    return f"{one_spelling(column)} ILIKE (SELECT {one_spelling('%(pattern)s::text')})"
