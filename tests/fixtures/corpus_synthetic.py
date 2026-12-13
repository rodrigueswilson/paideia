"""Entirely synthetic multi-page text-layer PDF for corpus store tests.

The text is invented for testing. The authors and years in it are fictitious.
The paragraph under "1.1 Retrieval" deliberately continues across the page
break with a hyphenated line wrap ("learn-" / "ing").
"""

from __future__ import annotations

HEADER = "Synthetic Learning Notes"

# (font size, x, y, text) per page; y is measured from the bottom of a 612x792 page.
PAGES = (
    (
        (9, 50, 760, HEADER),
        (18, 50, 700, "Chapter 1 Memory and Practice"),
        (14, 50, 660, "1.1 Retrieval"),
        (11, 50, 630, "Retrieval practice may improve later recall for some adult learners (Rowan, 2001)."),
        (11, 50, 615, "Rowan et al. (2003) reported that, e.g., short quizzes helped more than rereading."),
        (11, 50, 600, "Spacing often matters. Learners who space their practice tend to retain more over"),
        (11, 50, 585, "several weeks than learners who mass their practice into a single long learn-"),
        (9, 300, 40, "1"),
    ),
    (
        (9, 50, 760, HEADER),
        (11, 50, 720, "ing session, according to Ostrom and Pell (2010)."),
        (11, 50, 705, "This chapter argues that feedback should follow each attempt."),
        (14, 50, 665, "1.2 Feedback"),
        (11, 50, 635, "Feedback does not always help. Delayed feedback can reduce errors in children aged 8"),
        (11, 50, 620, "to 10 years (Pell, 2012). Dr. Ostrom found no difference for adults."),
        (9, 300, 40, "2"),
    ),
)


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def synthetic_book_pdf() -> bytes:
    """Return a small PDF built in memory with no third-party generator."""
    page_count = len(PAGES)
    font_obj = 3 + 2 * page_count
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{3 + 2 * index} 0 R" for index in range(page_count))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {page_count} >>".encode())
    for index, lines in enumerate(PAGES):
        content = 4 + 2 * index
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_obj} 0 R >> >> /Contents {content} 0 R >>".encode())
        ops = []
        for size, x, y, text in lines:
            ops.append(f"BT /F1 {size} Tf {x} {y} Td ({_escape(text)}) Tj ET")
        stream = "\n".join(ops).encode("ascii")
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    result = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(f"{number} 0 obj\n".encode())
        result.extend(obj + b"\nendobj\n")
    xref_at = len(result)
    result.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        result.extend(f"{offset:010d} 00000 n \n".encode())
    result.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode())
    return bytes(result)
