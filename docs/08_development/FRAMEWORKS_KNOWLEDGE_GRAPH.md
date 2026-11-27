# Frameworks knowledge graph

Open `http://127.0.0.1:8766/frameworks/graph` or select **Knowledge graph** from the Frameworks reader. The overview shows every reviewed claim with its concept labels. Select a concept to filter the overview, then open a claim. Follow the original PDF link to its cited page, open the approved post, or expand the Anki card to see its question, answer, and identifiers. **Back to overview** restores the filter and focus.

## Visual structure and CER

The overview uses a filterable grid with concept labels on each claim. The detail view keeps only the selected claim and related links in view. Our design judgment is that a grid is easier to scan than drawing every many-to-many line on a small screen. The choice is informed by [Ghoniem, Fekete and Castagliola's controlled comparison](https://mohammad.ghoniem.info/research/ivs-usability-2005.pdf), which found that the relative readability of graph layouts depends on size and task. The study does not test the Paideia layout.

The detail view adapts the [McNeill and Krajcik Claim, Evidence, and Reasoning framework](https://websites.umich.edu/~krajcik/McNeill%26Krajcik_mon.pdf) to source-based study.

- **Claim** shows the exact reviewed assertion.
- **Evidence** links to the supporting pages of the original PDFs.
- **Reasoning** shows the recorded rationale from the evidence review, when available. It documents how reviewers connected those pages to the claim.

Approved posts and Anki cards remain separate study links below the evidence and reasoning.

## How the graph is assembled

The loopback app projects the current graph on request. The reviewed claim ID is the central key and the active card fingerprint determines which revision is current. The graph reads the claim and editorial stores through read-only connections.

| Link | Origin |
| --- | --- |
| Claim → concept | Explicit topic assignment for the reviewed claim |
| Claim → supporting PDF page | Current supporting evidence with a verified original attachment and page |
| Claim → study post | Approved revision returned by the current private feed |
| Claim → Anki card | Card ID, note ID and wording from the current reviewed snapshot |

The original PDF endpoint resolves only a current graph page and verifies the original file before serving it. Concept assignments are topic labels. The earlier phrase-match graph remains useful for discovery. Its candidate mentions do not establish claim support or semantic relations between concepts.

## Configuration

Add `"graph_topics": "frameworks-graph-topics.json"` to the ignored local reader config. The topic file uses two objects. The first gives concept IDs and display labels. The second maps current claim IDs to one or more concept IDs.

```json
{
  "concepts": {"example-topic": "Example topic"},
  "claims": {"<64-character reviewed claim ID>": ["example-topic"]}
}
```

New or revised supported claims are visible under **Awaiting concept assignment** until tagged. When a card changes, import a fresh snapshot and review the new claim before assigning its topic. When a source or approval changes, reload the graph to read the revalidated projection.

The Frameworks deployment has 16 concepts, 25 reviewed claims, 23 original PDF pages, eight approved posts and 24 current Anki card records. Each of its 25 claims has all four link types.
