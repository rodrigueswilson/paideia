"""Explicit, source-checked editorial corrections for the local feed projection.

The upstream review and post records remain intact. A correction applies only to
the exact reviewed record and wording; upstream revisions cannot inherit it.
"""

CLAIM_ID = "claim:8536a5b9dfb90f2f2723e2f9dba313b70e5c7c0fbe316ee5420352341f1133b2"
POST_ID = "6a6cc86f4f518b4aec7681d46f8d534fffd53a7bbb9e3e81cae7692a628e5274"
CONCEPT_ID = "concept:translanguaging-reflection"
PDF_ID = "pdf:9c039315a24229359a6780c3fc6b23a3f137c694ce2c71d8242047dc22982ee2"
OLD = "A classroom activity in which students examine their own bilingualism, biliteracy and meaning-making resources alongside those of others."
REVISED = ("In translanguaging reflection, teachers invite students to reflect on "
           "their own bilingualism, biliteracy, and meaning-making resources in "
           "comparison with others’ repertoires.")
NOTE = "Feed wording corrected against the cited original PDF, page 14; upstream review wording is preserved."


def apply_corrections(posts: list[dict], claims: list[dict], concepts: list[dict]) -> None:
    for claim in claims:
        if (claim.get("id") == CLAIM_ID and claim.get("text") == OLD
                and any(source.get("pdf_id") == PDF_ID and source.get("page") == 14
                        for source in claim.get("sources", []))):
            claim["text"] = REVISED
            claim["editorial_correction"] = {"original": OLD, "note": NOTE}

    for post in posts:
        if post.get("id") != POST_ID:
            continue
        for claim in post.get("claims", []):
            if (claim.get("text") == OLD and any(14 in cite.get("pages", [])
                    for cite in claim.get("citations", []))):
                claim["text"] = REVISED
                claim["editorial_correction"] = {"original": OLD, "note": NOTE}
        for concept in post.get("concepts", []):
            if (concept.get("id") == "translanguaging-reflection"
                    and concept.get("definition") == OLD):
                concept["definition"] = REVISED
                concept["editorial_correction"] = {"original": OLD, "note": NOTE}

    for concept in concepts:
        if concept.get("id") != CONCEPT_ID:
            continue
        profile = concept.get("profile")
        if (isinstance(profile, dict) and profile.get("definition") == OLD
                and any(source.get("pdf_id") == PDF_ID and source.get("page") == 14
                        for source in profile.get("sources", []))):
            profile["definition"] = REVISED
            profile["editorial_correction"] = {"original": OLD, "note": NOTE}
