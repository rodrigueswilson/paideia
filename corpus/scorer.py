"""Evaluation harness (proposal section 6): score candidate claims against a reference set.

Model-free and deterministic. Phase 1 metrics:

- span alignment: every candidate span must be found in the stored sentence text;
- coverage and precision: candidates matched one-to-one to reference claims;
- support, by span containment for now: a matched candidate's aligned
  sentences must contain every sentence the reference claim needs;
- qualifier preservation (strict): every qualifier cue required by the
  reference claim must appear in the candidate claim (deterministic cue rules);
- attribution: the candidate cites the same first-author/year keys as the
  reference, or nothing when the reference is the chapter's own statement.

The reference set is private when it is built from real books; record only
its SHA-256 in shared documents.
"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re

from book_chapters.sentence_evidence import YEAR as SHARED_YEAR

from .text import normalize

STAGE = "score"
VERSION = "3"
REFERENCE_SCHEMA = "paideia.corpus.reference/1"
CANDIDATE_SCHEMA = "paideia.corpus.candidates/1"
# Pairing needs shared sentences; claim similarity only ranks pairs and drops claims with almost no
# shared content words. 0.3 dropped 12 of 16 correct tuning pairs and no wrong one, because drafted
# claims paraphrase their targets (correct pairs: 0.095-0.40); see the trial report, "Tuning split".
DEFAULT_PARAMS = {"min_claim_similarity": 0.05}

# ---------------------------------------------------------------- qualifier cues
_CUE_FORMS = {
    "hedge": {
        "some": "some", "many": "many", "most": "most", "few": "few", "several": "several",
        "may": "may", "might": "might", "can": "can", "could": "could", "often": "often",
        "sometimes": "sometimes", "usually": "usually", "generally": "generally", "typically": "typically",
        "rarely": "rarely", "seldom": "seldom", "likely": "likely", "unlikely": "unlikely",
        "possibly": "possibly", "probably": "probably", "perhaps": "perhaps", "tend": "tend", "tends": "tend",
        "tended": "tend", "suggest": "suggest", "suggests": "suggest", "suggested": "suggest",
        "appear": "appear", "appears": "appear", "appeared": "appear", "seem": "seem", "seems": "seem",
        "seemed": "seem", "partly": "partly", "partially": "partly", "mostly": "mostly", "mainly": "mainly",
        "largely": "largely", "only": "only", "always": "always",
    },
    "negation": {"not": "not", "no": "no", "never": "never", "none": "none", "neither": "neither",
                 "nor": "nor", "without": "without"},
    "comparison": {"more": "more", "less": "less", "fewer": "fewer", "greater": "greater", "lower": "lower",
                   "higher": "higher", "than": "than", "compared": "compared", "relative": "relative",
                   "better": "better", "worse": "worse", "difference": "difference", "different": "different"},
    "quantity": {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
                 "eight": "8", "nine": "9", "ten": "10", "half": "half", "twice": "twice", "double": "twice",
                 "percent": "percent", "per": "per"},
    "age_time": {"aged": "age", "age": "age", "ages": "age", "year": "year", "years": "year",
                 "month": "month", "months": "month", "week": "week", "weeks": "week", "day": "day",
                 "days": "day", "old": "old", "older": "older", "younger": "younger"},
    "population": {"child": "child", "children": "child", "adult": "adult", "adults": "adult",
                   "infant": "infant", "infants": "infant", "adolescent": "adolescent",
                   "adolescents": "adolescent", "student": "student", "students": "student",
                   "learner": "learner", "learners": "learner", "teacher": "teacher", "teachers": "teacher",
                   "participant": "participant", "participants": "participant", "bilingual": "bilingual",
                   "monolingual": "monolingual"},
}
CUES = {form: (category, key) for category, forms in _CUE_FORMS.items() for form, key in forms.items()}
YEAR_TOKEN = re.compile(r"(?:18|19|20)\d{2}")
WORD = re.compile(r"\d+(?:\.\d+)?%?|[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)


def cues(text: str) -> set[tuple[str, str]]:
    """Deterministic qualifier cues as ``(category, canonical form)`` pairs."""
    found = set()
    for token in WORD.findall(text.casefold().replace("’", "'")):
        if token[0].isdigit():
            if YEAR_TOKEN.fullmatch(token):  # citation years are not quantities
                continue
            found.add(("quantity", token.rstrip("%")))
            if token.endswith("%"):
                found.add(("quantity", "percent"))
            continue
        if token == "cannot":
            found.update({CUES["can"], CUES["not"]})
            continue
        if token.endswith("n't"):
            found.add(CUES["not"])
            token = {"won't": "will", "can't": "can"}.get(token, token[:-3])
        if token in CUES:
            found.add(CUES[token])
    return found


def qualifier_check(claim: str, span_text: str) -> list[tuple[str, str]]:
    """Proposal 4.4 rule: cues present in the spans but missing from the claim."""
    return sorted(cues(span_text) - cues(claim))


def required_cues(item: dict) -> set[tuple[str, str]]:
    if item.get("qualifiers"):
        return set().union(*(cues(value) for value in item["qualifiers"]))
    return cues(item["claim"])


# ---------------------------------------------------------------- attribution
YEAR = re.compile(rf"\b{SHARED_YEAR}\b")  # the citation year rule of book_chapters.sentence_evidence
SURNAME = re.compile(r"\b[^\W\d_][^\W\d_'’-]*(?:[-'’][^\W\d_]+)*", re.UNICODE)
NOT_SURNAMES = {"et", "al", "and", "in", "see", "cf", "e", "g", "i", "also", "for", "review", "s"}


def citation_key(citation: str) -> tuple[str, str] | None:
    """First author surname and year, e.g. 'Rowan et al. (2003)' -> ('rowan', '2003')."""
    years = YEAR.findall(citation)
    names = [name for name in SURNAME.findall(citation) if name.casefold() not in NOT_SURNAMES]
    if not years or not names:
        return None
    surname = re.sub(r"['’]s$", "", names[0])
    return surname.casefold(), years[0]


def attribution_keys(citations) -> set:
    return {key for key in (citation_key(value) for value in citations or []) if key}


def attribution_correct(reference: dict, candidate: list[str]) -> bool:
    attribution = reference.get("attribution") or {"type": "own"}
    keys = attribution_keys(candidate)
    if attribution["type"] == "own":
        return not keys
    return keys == attribution_keys(attribution.get("citations"))


# ---------------------------------------------------------------- sentences and alignment
QUOTE_MARKS = str.maketrans({mark: '"' for mark in
                             "'`‘’‚‛“”„‟′″"})
MIN_TYPOGRAPHIC = 20  # non-space characters a quote needs before typographic matching is tried


def typographic(value: str) -> tuple[str, list[int]]:
    """Fold quotation marks and case and drop whitespace; also return each kept character's offset.

    Extractors differ in quote rendering and in spaces around punctuation and
    inside kerned words ("term ," / "term,", "Y et" / "Yet"). Quotes taken from
    one extraction still locate in another when compared in this form.
    """
    kept, offsets = [], []
    for offset, character in enumerate(value):
        if character.isspace():
            continue
        kept.append(character.translate(QUOTE_MARKS).casefold())
        offsets.append(offset)
    return "".join(kept), offsets


class SentenceIndex:
    """Ordered sentence texts and a joined text for locating quotes across boundaries."""

    def __init__(self, rows):
        self.ids, self.texts, self.starts = [], [], []
        position = 0
        for sentence_id, text in rows:
            self.ids.append(sentence_id)
            self.texts.append(text)
            self.starts.append(position)
            position += len(text) + 1
        self.joined = " ".join(self.texts)
        self.folded = self.joined.casefold()
        self.typographic, self.typographic_offsets = typographic(self.joined)
        self.by_id = dict(zip(self.ids, self.texts))

    @classmethod
    def from_mapping(cls, mapping: dict):
        return cls(mapping.items())

    @classmethod
    def from_store(cls, db, extraction_id: str | None = None):
        sql = "SELECT sentence_id, text FROM sentences"
        args = ()
        if extraction_id:
            sql += " WHERE extraction_id=?"
            args = (extraction_id,)
        return cls((row[0], row[1]) for row in db.execute(sql + " ORDER BY extraction_id, ordinal", args))

    def covering(self, start: int, end: int) -> list[str]:
        return [sentence_id for sentence_id, first, text in zip(self.ids, self.starts, self.texts)
                if first < end and start < first + len(text)]

    def align(self, span: dict) -> tuple[list[str], str]:
        """Return (sentence IDs, mode); an empty list means the span did not align."""
        quote = normalize(span.get("quote") or "")
        sentence_id = span.get("sentence_id")
        if sentence_id is not None:
            text = self.by_id.get(sentence_id)
            if text is None:
                return [], "unknown_sentence"
            if not quote or quote in text:
                return [sentence_id], "sentence_exact"
            if quote.casefold() in text.casefold():
                return [sentence_id], "sentence_casefold"
            if typographic(quote)[0] in typographic(text)[0]:
                return [sentence_id], "sentence_typographic"
            return [], "quote_not_in_sentence"
        if not quote:
            return [], "empty_quote"
        for haystack, needle, mode in ((self.joined, quote, "exact"), (self.folded, quote.casefold(), "casefold")):
            at = haystack.find(needle)
            if at >= 0:
                if haystack.find(needle, at + 1) >= 0:
                    return [], "ambiguous"
                return self.covering(at, at + len(needle)), mode
        needle = typographic(quote)[0]
        if len(needle) >= MIN_TYPOGRAPHIC:
            at = self.typographic.find(needle)
            if at >= 0:
                if self.typographic.find(needle, at + 1) >= 0:
                    return [], "ambiguous"
                first, last = self.typographic_offsets[at], self.typographic_offsets[at + len(needle) - 1]
                return self.covering(first, last + 1), "typographic"
        return [], "not_found"


def align_spans(index: SentenceIndex, spans) -> tuple[list[str], list[dict]]:
    sentences, details = [], []
    for span in spans or []:
        found, mode = index.align(span)
        details.append({"mode": mode, "sentences": found})
        sentences.extend(found)
    return list(dict.fromkeys(sentences)), details


# ---------------------------------------------------------------- loading
def file_sha256(path) -> str:
    return sha256(Path(path).read_bytes()).hexdigest()


def load_reference(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != REFERENCE_SCHEMA:
        raise ValueError(f"Reference set must declare schema {REFERENCE_SCHEMA}")
    ids = [item.get("id") for item in data.get("items", [])]
    if not ids or None in ids or len(set(ids)) != len(ids):
        raise ValueError("Reference items need unique IDs")
    for item in data["items"]:
        if not item.get("claim") or not (item.get("support") or item.get("spans")):
            raise ValueError(f"Reference item {item['id']} needs a claim and support")
        attribution = item.get("attribution") or {"type": "own"}
        if attribution.get("type") not in {"own", "reported"}:
            raise ValueError(f"Reference item {item['id']} has an unknown attribution type")
    return data


def from_legacy(row: dict, index: int) -> dict:
    """Adapt a ``book_chapters`` claim-candidate record (sources[].quote, attribution) to this format."""
    return {"id": row.get("id") or f"legacy-{index}", "claim": row.get("claim", ""),
            "spans": [{"quote": source.get("quote", "")} for source in row.get("sources", [])],
            "attribution": list(row.get("attribution") or [])}


def load_candidates(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):  # legacy candidate list
        return {"schema": CANDIDATE_SCHEMA, "method": "legacy", "candidates":
                [from_legacy(row, index) for index, row in enumerate(data, 1)]}
    if data.get("schema") != CANDIDATE_SCHEMA:
        raise ValueError(f"Candidates must declare schema {CANDIDATE_SCHEMA} or be a legacy list")
    return data


# ---------------------------------------------------------------- scoring
STOPWORDS = frozenset("""a an the of in on for to and or but by with from at as is are was were be been being that
this these those it its their his her they them than then which who whom whose into about over under after before
also such between within during per""".split())


def content_words(text: str) -> list[str]:
    return [token for token in WORD.findall(text.casefold()) if token not in STOPWORDS]


def similarity(first: str, second: str) -> float:
    left, right = content_words(first), content_words(second)
    if not left or not right:
        return 0.0
    common = sum(min(left.count(word), right.count(word)) for word in set(left))
    if not common:
        return 0.0
    precision, recall = common / len(left), common / len(right)
    return 2 * precision * recall / (precision + recall)


def _rate(numerator: int, denominator: int):
    return round(numerator / denominator, 4) if denominator else None


def score(reference: dict, candidates: dict, index: SentenceIndex, *, split: str | None = None,
          params: dict | None = None, kind: str | None = None) -> dict:
    """Score candidates against the reference items of ``split`` (and ``kind``, e.g. ``paragraph_claim``)."""
    params = {**DEFAULT_PARAMS, **(params or {})}
    items = [item for item in reference["items"] if (split is None or item.get("split") == split)
             and (kind is None or item.get("kind") == kind)]
    refs = []
    for item in items:
        support = list(item.get("support") or [])
        unknown = [sentence_id for sentence_id in support if sentence_id not in index.by_id]
        if unknown:
            raise ValueError(f"Reference item {item['id']} cites unknown sentences: {unknown}")
        aligned, _ = align_spans(index, item.get("spans"))
        if item.get("spans") and not aligned:
            raise ValueError(f"Reference item {item['id']} spans do not align with the sentences")
        refs.append({"item": item, "sentences": set(support) | set(aligned)})

    rows = []
    for candidate in candidates["candidates"]:
        aligned, details = align_spans(index, candidate.get("spans"))
        fully = bool(details) and all(detail["sentences"] for detail in details)
        span_text = " ".join(index.by_id[sentence_id] for sentence_id in aligned)
        rows.append({"candidate": candidate, "sentences": set(aligned), "aligned": fully, "details": details,
                     "span_qualifier_flags": qualifier_check(candidate.get("claim", ""), span_text) if fully else []})

    pairs = []
    for c_index, row in enumerate(rows):
        if not row["aligned"]:
            continue
        for r_index, ref in enumerate(refs):
            overlap = row["sentences"] & ref["sentences"]
            if not overlap:
                continue
            claim_similarity = similarity(row["candidate"].get("claim", ""), ref["item"]["claim"])
            if claim_similarity < params["min_claim_similarity"]:
                continue
            jaccard = len(overlap) / len(row["sentences"] | ref["sentences"])
            pairs.append((claim_similarity + jaccard, c_index, r_index, claim_similarity))
    pairs.sort(key=lambda pair: (-pair[0], pair[1], pair[2]))
    used_c, used_r, matches = set(), set(), []
    for total, c_index, r_index, claim_similarity in pairs:
        if c_index in used_c or r_index in used_r:
            continue
        used_c.add(c_index)
        used_r.add(r_index)
        row, ref = rows[c_index], refs[r_index]
        required = required_cues(ref["item"])
        missing = sorted(required - cues(row["candidate"].get("claim", "")))
        matches.append({
            "candidate": row["candidate"].get("id"), "reference": ref["item"]["id"],
            "claim_similarity": round(claim_similarity, 4),
            "supported": ref["sentences"] <= row["sentences"],
            "missing_qualifiers": [f"{category}:{form}" for category, form in missing],
            "attribution_correct": attribution_correct(ref["item"], row["candidate"].get("attribution")),
        })

    total_spans = sum(len(row["details"]) for row in rows)
    aligned_spans = sum(bool(detail["sentences"]) for row in rows for detail in row["details"])
    metrics = {
        "references": len(refs), "candidates": len(rows), "matched": len(matches),
        "span_alignment_rate": _rate(sum(row["aligned"] for row in rows), len(rows)),
        "span_level_alignment_rate": _rate(aligned_spans, total_spans),
        "coverage": _rate(len(matches), len(refs)),
        "precision": _rate(len(matches), len(rows)),
        "support_rate": _rate(sum(match["supported"] for match in matches), len(matches)),
        "qualifier_preservation_strict": _rate(sum(not match["missing_qualifiers"] for match in matches), len(matches)),
        "attribution_accuracy": _rate(sum(match["attribution_correct"] for match in matches), len(matches)),
        "candidates_with_span_qualifier_flags": sum(bool(row["span_qualifier_flags"]) for row in rows),
    }
    return {
        "split": split, **({"kind": kind} if kind else {}), "params": params, "metrics": metrics, "matches": matches,
        "unmatched_references": [ref["item"]["id"] for index_, ref in enumerate(refs) if index_ not in used_r],
        "unmatched_candidates": [row["candidate"].get("id") for index_, row in enumerate(rows) if index_ not in used_c],
        "unaligned_candidates": [row["candidate"].get("id") for row in rows if not row["aligned"]],
        "span_qualifier_flags": {row["candidate"].get("id"): [f"{c}:{f}" for c, f in row["span_qualifier_flags"]]
                                 for row in rows if row["span_qualifier_flags"]},
    }


def run_score(reference_path, candidates_path, *, db=None, extraction_id=None, split=None, record=False,
              params=None, kind=None) -> dict:
    """Load both files, score, and optionally record the result as a ``score`` run in the store."""
    reference = load_reference(reference_path)
    candidates = load_candidates(candidates_path)
    if reference.get("sentences"):
        index = SentenceIndex.from_mapping(reference["sentences"])
        sentence_source = "reference_file"
    elif db is not None:
        index = SentenceIndex.from_store(db, extraction_id)
        sentence_source = "store"
    else:
        raise ValueError("The reference set has no sentences; pass a corpus store")
    hashes = {"reference_sha256": file_sha256(reference_path), "candidates_sha256": file_sha256(candidates_path),
              "sentences_sha256": sha256(index.joined.encode()).hexdigest()}
    result = {**hashes, "sentence_source": sentence_source, "method": candidates.get("method"),
              **score(reference, candidates, index, split=split, params=params, kind=kind)}
    if record:
        if db is None:
            raise ValueError("Recording a score run needs a corpus store")
        from .runner import Stage, run_stage
        from .store import hash_value

        def recorded(_db, _subject, _params):
            return {"metrics": result["metrics"], "split": split, **({"kind": kind} if kind else {}),
                    "method": candidates.get("method"),
                    **hashes, "output_hash": hash_value(result["metrics"])}

        stage = Stage(STAGE, VERSION, recorded, {**DEFAULT_PARAMS, **(params or {}), "split": split,
                                                 **({"kind": kind} if kind else {})})
        # The subject names the reference set and the candidates together, so scoring several
        # candidate files against one reference set reuses each earlier run.
        subject = hash_value({"reference": hashes["reference_sha256"], "candidates": hashes["candidates_sha256"]})
        run = run_stage(db, stage, subject, hash_value(hashes))
        # A skipped run means an identical scoring was stored before; check that it reproduces.
        result["run"] = {"run_id": run["run_id"], "status": run["status"],
                         "reproduces_stored_metrics": run["output_hash"] == hash_value(result["metrics"])}
    return result
