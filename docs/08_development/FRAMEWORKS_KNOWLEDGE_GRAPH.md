# Frameworks knowledge graph

Open `http://127.0.0.1:8766/frameworks/graph` or select **Knowledge graph** from the Frameworks reader. The default **Connections map** draws lines from concept nodes to reviewed claim nodes. Select a concept to see its profile and highlight its connections. Select a claim to open CER, follow its original PDF links, open an approved post, or expand its Anki card. **Claim list** offers a text view, and **Back to overview** restores the filter and focus.

## Visual structure and CER

The map arranges concepts and claims in two columns and draws their connections. Filtering reduces crossings and keeps related concepts visible. On narrow screens the map scrolls inside its own region. The list keeps the same filter and puts readable claim text beside the concept labels. This supports the different reading tasks discussed in [Ghoniem, Fekete and Castagliola's controlled comparison](https://mohammad.ghoniem.info/research/ivs-usability-2005.pdf).

The detail view adapts the [McNeill and Krajcik Claim, Evidence, and Reasoning framework](https://websites.umich.edu/~krajcik/McNeill%26Krajcik_mon.pdf) to source-based study.

- **Claim** shows the exact reviewed assertion.
- **Evidence** shows the source review notes and the extracted supporting passages for each cited page. The passage panel can be collapsed, and the original PDF page link stays available for checking the extraction in context.
- **Reasoning** shows the recorded rationale from the evidence review, when available. It documents how reviewers connected those pages to the claim.

Approved posts and Anki cards remain separate study links below the evidence and reasoning. Current Anki cards with a partially supported statement show a visible **Evidence qualification**. The claim map includes fully supported claims.

## Concept profiles

Each Frameworks concept has a definition linked to supporting pages, an example, and a suggested action for a bilingual teacher. The profile labels examples from the sources and links their original pages. It labels constructed scenarios as **Illustrative example**. The classroom action is a suggested application of the concept.

For example, funds of identity distinguishes resources a person uses to define or express themselves from a claim about who wrote the primary article. Both the concept profile and the authorship claim link to the same original page for their respective purposes.

## How the graph is assembled

The loopback app projects the current graph on request. The reviewed claim ID is the central key and the active card fingerprint determines which revision is current. The graph reads the claim and editorial stores through read-only connections.

| Link | Origin |
| --- | --- |
| Claim → concept | Explicit topic assignment for the reviewed claim |
| Claim → supporting PDF page | Current supporting evidence with a verified original attachment and page |
| Claim → study post | Approved revision returned by the current private feed |
| Claim → Anki card | Card ID, note ID and wording from the current reviewed snapshot |

When a new reviewed claim has no approved post containing its exact claim ID, the graph can link to an approved post with its primary concept profile as related reading.

Evidence content follows each claim's reviewed extraction locators. Other text on the same page stays available through the original PDF. The page review notes describe what the reviewer identified there, and Reasoning shows the claim-level judgment.

The original PDF endpoint resolves only a current graph page and verifies the original file before serving it. Concept assignments are topic labels. The earlier phrase-match graph remains useful for discovery. Its candidate mentions do not establish claim support or semantic relations between concepts.

## Configuration

Add `"graph_topics": "frameworks-graph-topics.json"` to the ignored local reader config. The topic file uses two objects. The first gives concept IDs and display labels. The second maps current claim IDs to one or more concept IDs.

When the latest card-review database differs from the editorial evidence snapshot, set `graph_review_db` and `graph_claim_topics` together. The graph resolves current card fingerprints and evidence from that database and maps those claim IDs using the supplied topics file. The reader continues to resolve the exact approved post revisions through its editorial evidence snapshot.

```json
{
  "concepts": {"example-topic": "Example topic"},
  "claims": {"<64-character reviewed claim ID>": ["example-topic"]}
}
```

New or revised supported claims are visible under **Awaiting concept assignment** until tagged. When a card changes, import a fresh snapshot and review the new claim before assigning its topic. When a source or approval changes, reload the graph to read the revalidated projection.

An optional `profiles` object maps each concept ID to `definition`, `definition_sources`, `example`, and `practice`. A source reference specifies `claim_id`, Zotero `item`, and original PDF `page`. A sourced example has `kind: "source"` and `sources`. An illustrative example has `kind: "illustrative"` and no source assertions. The app resolves these references through the associated current reviewed claims. A definition whose evidence can no longer be resolved awaits review.

The Frameworks deployment has 16 concept profiles, 38 supported claims, 23 original PDF pages, eight approved posts and links to all 28 current Anki cards. Two cards display evidence qualifications alongside their narrower supported claims.
