"""Repair line wraps in derived PDF reading text while retaining page provenance."""
import re


# Horizontal whitespace around one physical line ending. Paragraph and page
# boundaries are kept out of the match.
TOKEN = r"[^\W_]+"
WRAP = re.compile(rf"(?P<left>{TOKEN})(?P<mark>[-\u00ad\u2010\u2011])"
                  rf"[^\S\r\n]*(?:\r\n|\r|\n)[^\S\r\n]*(?=(?P<right>{TOKEN}))")
INLINE_COMPOUND = re.compile(rf"\b{TOKEN}(?:[-\u2010\u2011]{TOKEN})+\b")
COMPOUND_FIRST = frozenset({"cross", "double", "half", "multi", "non", "quasi", "self", "single", "well"})
COMPOUND_SECOND = frozenset({"day", "days", "based", "dependent", "free", "month", "months",
                             "old", "oriented", "related", "speaking", "term", "year", "years"})
HARD_MARKS = str.maketrans("\u2010\u2011", "--")


def repair_line_wraps(text):
    """Join PDF words before whitespace is collapsed.

    Text extraction can give a typesetting hyphen and a lexical hyphen the
    same ASCII character. Preserve explicit hard hyphens and recognizable
    compounds or names. Other word-internal ASCII wraps are treated as
    discretionary. The caller retains the original per-page text.
    """
    spellings = {word.casefold().translate(HARD_MARKS) for word in INLINE_COMPOUND.findall(text)}

    def join(match):
        left, mark, right = match.group("left", "mark", "right")
        if mark == "\u00ad":
            return left
        compound = f"{left}-{right}".casefold()
        keep = (mark != "-" or right[0].isupper() or not (left.isalpha() and right.isalpha())
                or compound in spellings or left.casefold() in COMPOUND_FIRST
                or right.casefold() in COMPOUND_SECOND)
        return left + (mark if keep else "")

    return WRAP.sub(join, text).replace("\u00ad", "")
