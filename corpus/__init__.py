"""Corpus store, phase 1 of the extraction pipeline redesign (structure and baseline).

One SQLite file holds documents, extractions, pages, Docling nodes with their
hierarchy, sentences with character offsets, an FTS5 index and a record of
every stage run. Nothing in this package calls a model.
"""
