# Private Frameworks reader

Open `http://127.0.0.1:8766/frameworks` in the locally configured Paideia app. Choose a post to read the supported claims and original page citations. Select **Practice recall** to see its question, enter a private answer if helpful, and **Show key points** to compare with the reviewed claims. Previous and Next move through the posts in the current mode.

References in both modes place the full author list, publication year, title, and original PDF page on separate lines. Long names and titles wrap naturally. Each reference has semantic field labels for screen readers.

For a given claim, multiple citations to the same source record and PDF are displayed as one reference with its pages in ascending order. For example, the page line can read `original PDF pp. 1, 3`.

**Concepts in practice** appears in the reading view and after **Show key points** in recall practice. Each concept includes a definition with original PDF citations, an example labeled **Example from the sources** or **Illustrative example**, and a **Bilingual classroom suggestion**. Examples from the sources include their own original PDF citations.

Use the top navigation to switch between **Posts**, **Concepts**, **Claims**, and the **Connections** map. Open a claim for its PDF evidence, related posts, and Anki card. See [the graph guide](FRAMEWORKS_KNOWLEDGE_GRAPH.md) for setup.

A sourced example can include a separately labeled **Interpretation** when the post adds a possible reading for study. Its source citation stays with the sourced portion of the example.

Answers live in the current tab's memory. Refreshing or closing the tab clears them. The reader fetches approved posts on entry and when you select Reload posts.

## Local setup

Create an ignored `data/frameworks-app-config.json` with the following keys. Relative paths are resolved from the configuration file's directory. Include the manifests for every source batch represented in the editorial database.

```json
{
  "editorial_db": "frameworks-editorial.sqlite",
  "review_db": "frameworks-revised-evidence.sqlite",
  "bibliography": "frameworks-bibliography.json",
  "source_db": "path/to/real_sources.sqlite",
  "manifests": ["path/to/first-manifest.json", "path/to/second-manifest.json"]
}
```

The bibliography is an ignored local JSON list. Each row supplies `zotero_item_key`, `document_sha256`, `authors` as a list of names in byline order, and `year` as a four-digit number. Check the cited work's byline and edition or journal issue before adding an entry. The reader requires an exact record and PDF hash match for every citation. Update this file and restart the local reader when a new source enters the feed.

```powershell
python -m paideia_pilot.server --private-feed-config data/frameworks-app-config.json
```

The private routes are enabled by explicit configuration. They read the current approved editorial feed through read-only connections on loopback. Each feed fetch revalidates claim currency, source locators and attachment hashes through the existing editorial handoff. The browser receives post text, questions and page citations. The reader uses browser memory for practice, while the synthetic pilot keeps its existing store and synthetic study flow.

For the Frameworks collection, verification found eight approved posts and 25 cited claims. Browser checks covered the desktop list, narrow-screen picker, page citations, note entry, recall reveal, and navigation.
