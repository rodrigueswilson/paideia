# Frameworks knowledge graph

Open `http://127.0.0.1:8766/frameworks/graph` or select **Knowledge graph** from the Frameworks reader. Pick a concept and a reviewed claim. Follow the original PDF link to its cited page, open the approved post, or expand the Anki card to see its question, answer, and identifiers.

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
