"""A local graph view of the R3 concepts, with their review decisions (read-only; output is one HTML page).

Nodes are concepts with a definition and the sources that define them. Each concept and each quote carries its review
status from the latest decisions (D-042, D-068, D-074): accepted, rejected, deferred, or ``candidate`` while open. The
page hides rejected concepts and quotes unless asked. A concept merged into another (D-075) is not a node of its own:
the kept concept lists its label and shows its quotes. The page only shows decisions; it makes none.

Edges are "defined in" (concept to source, with the printed page), and the verifier's labels, which nobody has
reviewed: "broader/narrower", "same" where the merge is undecided or deferred, and (hidden by default) "related".
Links of merged concepts move to the kept concept, and a rejected merge removes its "same" link. Citations come from
the local Zotero API when it is running (read-only GET), otherwise from the store's title and year. With
``--zotero``, each quote also links into Zotero: at its Paideia highlight when ``corpus.quote_highlights`` has made
one (D-069), otherwise at its page.

The page holds verbatim source quotes, so write it under the Git-ignored ``data/`` folder and do not publish it.

    python -m corpus.concept_graph --db STORE --out data/.../concept_graph.html [--extra extra.json] [--zotero]

Undecided alias proposals show as "same" for an abbreviation and as "related" otherwise.

``--extra`` adds concepts proposed outside the store: a JSON list of
``{label, source, unit_id, char_start, char_end, quote, strength, origin, grade?}``. An extra concept whose
normalized label matches a store concept is attached to it as a second definition.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from urllib.request import urlopen

from . import concept_merging, concept_review as R
from .quote_pages import page_label, quote_pages
from .concepts import norm_key

ZOTERO = "http://127.0.0.1:23119/api/users/0/items/{key}?include=bib,data&style=apa"


def _page(db, unit_id: str, char_start: int, char_end: int | None = None) -> str | None:
    """Printed page label (reviewed folio first) of the page where the quote starts."""
    return page_label(db, unit_id, char_start, char_end)


def citations(db, keys, *, zotero: bool) -> dict[str, dict]:
    out = {}
    for key in sorted(keys):
        meta = db.execute("SELECT title, year, item_type FROM source_meta WHERE zotero_item_key=?", (key,)).fetchone()
        entry = {"key": key, "title": meta[0] if meta else key, "year": meta[1] if meta else None,
                 "type": meta[2] if meta else None, "bib": None}
        if zotero:
            try:
                with urlopen(ZOTERO.format(key=key), timeout=5) as response:
                    item = json.load(response)
                entry["bib"] = item.get("bib")
                creators = item.get("data", {}).get("creators", [])
                entry["authors"] = [c.get("lastName") or c.get("name", "") for c in creators
                                    if c.get("creatorType") in ("author", "editor")]
            except OSError:
                pass
        out[key] = entry
    return out


class ZoteroLinks:
    """``zotero://open-pdf`` links for the quotes: at the quote's Paideia highlight when Zotero holds one (D-069),
    otherwise at its page. Read-only local API calls, as for the review screen."""

    def __init__(self, db):
        from .concept_review_server import Attachments
        from .quote_highlights import Readback

        self.db, self.attachments, self.highlights = db, Attachments(True), Readback(True, ttl=3600)

    def link(self, source: str, unit_id: str, start: int, end: int, quote: str) -> tuple[str | None, str | None]:
        from .quote_highlights import open_link

        doc = self.db.execute("""SELECT e.document_id, d.page_count FROM units u JOIN extractions e USING(extraction_id)
                                 LEFT JOIN documents d ON d.document_id=e.document_id WHERE u.unit_id=?""",
                              (unit_id,)).fetchone()
        found = quote_pages(self.db, unit_id, start, end)
        pdf_page = found[1][0] if found and found[1] else None
        attachment = self.attachments.key(source, doc[0], doc[1]) if doc else None
        if not attachment or not pdf_page:
            return None, None
        marked = self.highlights.find(attachment[0], pdf_page - 1, quote)
        return open_link(attachment[0], pdf_page, marked), "quote" if marked else "page"


def label_hierarchy(nodes) -> list[dict]:
    """Code-made "narrower by label" candidates: a label that ends with another concept's whole label after
    extra modifier words ("semantic transfer" -> "transfer"). Only the nearest such head is linked."""
    words = {node["id"]: norm_key(node["label"]).split() for node in nodes}
    heads = {" ".join(w): cid for cid, w in words.items() if w}
    out = []
    for cid, w in words.items():
        for k in range(1, len(w)):
            head = heads.get(" ".join(w[k:]))
            if head is not None and head != cid:
                out.append({"source": cid, "target": head, "kind": "broader_label"})
                break
    return out


def merge_same_quotes(definitions: list[dict]) -> list[dict]:
    """One definition per quote: the local pipeline and the agent often find the same span in the same source.

    Two definitions from one source merge when their quotes are equal or one contains the other. The kept one is
    an accepted one before any other (so a status always belongs to the quote shown), a rejected one last, then the
    stronger (``defines`` over ``partial``), then the longer quote; ``found_by`` lists every finder, and
    ``origin`` stays ``local`` when the local pipeline was one of them, so the page's agent filter still works.
    """
    def rank(d):
        return ({"accepted": 1, "rejected": -1}.get(d.get("status"), 0), d["strength"] == "defines", len(d["quote"]))

    kept: list[dict] = []
    for d in definitions:
        d = {**d, "found_by": list(d.get("found_by") or [d["origin"]])}
        twin = next((k for k in kept if k["source"] == d["source"] and k["source"]
                     and (k["quote"] in d["quote"] or d["quote"] in k["quote"])), None)
        if twin is None:
            kept.append(d)
            continue
        found_by = list(dict.fromkeys(twin["found_by"] + d["found_by"]))
        if rank(d) > rank(twin):
            twin.clear()
            twin.update(d)
        twin["found_by"] = found_by
        twin["origin"] = "local" if "local" in found_by else twin["origin"]
    return kept


def _concepts(db, res) -> dict[str, dict]:
    """One node per concept that has a definition, merges applied, with the quotes of every concept merged into it."""
    queue = R.concept_queue(db)
    decided = R.latest(db, "concept")
    rows = {c["concept_id"]: (c["pref_label"], c["status"]) for c in queue}
    nodes: dict[str, dict] = {}
    for c in sorted(queue, key=lambda c: res.of(c["concept_id"]) != c["concept_id"]):  # a kept concept's quotes first
        cid = res.of(c["concept_id"])
        if cid not in nodes:
            if cid not in rows:  # the kept concept has no quote of its own
                label, revision = db.execute("SELECT pref_label, revision FROM concepts WHERE concept_id=?",
                                             (cid,)).fetchone()
                rows[cid] = label, R.state(decided.get(cid), revision)
            label, status = rows[cid]
            nodes[cid] = {"id": cid, "label": label, "status": status, "merged": [], "definitions": [],
                          "reviewer": decided[cid]["reviewer"] if status != "candidate" else None}
        node = nodes[cid]
        for g in R.grouped_definitions(db, c["concept_id"]):
            found_by = list(dict.fromkeys("local" if o == "search" else o for o in g["found_by"]))
            d = {"source": g["source"], "page": g["page"], "quote": g["quote"], "strength": g["strength"],
                 "status": g["status"], "origin": "local" if "local" in found_by else found_by[0],
                 "found_by": found_by, "_span": (g["unit_id"], g["char_start"], g["char_end"])}
            if g["skipped"]:
                d["skipped"] = g["skipped"]  # D-070: left out at a page break
            if c["concept_id"] != cid:
                d["from"] = c["pref_label"]
            node["definitions"].append(d)
    for g in res.groups:
        if g["canonical"] in nodes:
            nodes[g["canonical"]]["merged"] = g["merged_labels"]
    return nodes


def concept_links(db, concepts: dict, res) -> list[dict]:
    """The verifier's links and the undecided alias proposals between the nodes, merges applied."""
    merge_state = {m["merge_id"]: m["status"] for m in R.merge_queue(db)}
    out, seen, linked = [], set(), set()

    def add(a, b, kind):
        a, b = res.of(a), res.of(b)
        if a == b or a not in concepts or b not in concepts:
            return
        key = (a, b, kind) if kind == "broader" else (*sorted((a, b)), kind)
        if key not in seen:
            seen.add(key)
            linked.add(frozenset((a, b)))
            out.append({"source": a, "target": b, "kind": kind})

    for merge_id, a, b, relation, broader in db.execute(
            """SELECT merge_id, m.concept_a, m.concept_b, v.relation, v.broader_id FROM concept_merge_verdicts v
               JOIN concept_merges m USING(merge_id)
               WHERE v.relation IN ('same','broader_narrower','related')""").fetchall():
        if relation == "broader_narrower":
            add(*((b, a) if broader == a else (a, b)), "broader")
        elif relation == "related" or merge_state.get(merge_id) != "rejected":
            add(a, b, relation)
    for merge_id, a, b, method in db.execute(
            """SELECT merge_id, concept_a, concept_b, method FROM concept_merges
               WHERE status='candidate' AND method IN ('string','abbreviation')""").fetchall():
        if frozenset((res.of(a), res.of(b))) in linked:
            continue
        # an abbreviation names the other concept; an agent's other aliases are often near-synonyms only
        kind = "same" if method == "abbreviation" else "related"
        if kind == "related" or merge_state.get(merge_id) != "rejected":
            add(a, b, kind)
    return out


def build_graph(db, extra=(), *, zotero=False) -> dict:
    db.row_factory = sqlite3.Row
    res = concept_merging.resolve(db)
    concepts = _concepts(db, res)
    by_key: dict[str, str] = {}
    for node in concepts.values():
        by_key.setdefault(norm_key(node["label"]), node["id"])
    for node in concepts.values():
        for label in node["merged"]:
            by_key.setdefault(norm_key(label), node["id"])
    for e in extra:
        cid = by_key.get(norm_key(e["label"]))
        if cid is None:
            cid = by_key[norm_key(e["label"])] = "x:" + norm_key(e["label"])
            concepts[cid] = {"id": cid, "label": e["label"], "status": "candidate", "reviewer": None, "merged": [],
                             "definitions": []}
        concepts[cid]["definitions"].append(
            {"source": e["source"], "page": _page(db, e["unit_id"], e["char_start"]), "quote": e["quote"],
             "strength": e["strength"], "status": "candidate", "origin": e.get("origin", "extra"),
             "grade": e.get("grade"), "_span": (e["unit_id"], e["char_start"], e["char_end"])})
    links = ZoteroLinks(db) if zotero else None
    edges = []
    for node in concepts.values():
        node["definitions"] = merge_same_quotes(node["definitions"])
        for d in node["definitions"]:
            span = d.pop("_span")
            if not d["source"]:
                continue
            if links:
                d["zotero"], d["zotero_at"] = links.link(d["source"], *span, d["quote"])
            edges.append({"source": node["id"], "target": "s:" + d["source"], "kind": "defined_in",
                          "page": d["page"], "origin": d["origin"], "status": d["status"]})
    edges += concept_links(db, concepts, res)
    # a rejected concept is no head: "x transfer" then links to the next shorter label that still stands
    edges += label_hierarchy([n for n in concepts.values() if n["status"] != "rejected"])
    keys = {e["target"][2:] for e in edges if e["kind"] == "defined_in"}
    sources = citations(db, keys, zotero=zotero)
    return {"concepts": list(concepts.values()), "sources": list(sources.values()), "edges": edges}


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>R3 concept graph</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#fbfaf7;--ink:#1f2328;--muted:#6b7280;--line:#d8d4cc;--accent:#2f5d8a;--src:#a0522d;--rejected:#a3a3a3}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;color:var(--ink);background:var(--bg);display:grid;grid-template-columns:1fr 380px;grid-template-rows:auto 1fr;height:100vh}
header{grid-column:1/3;padding:10px 16px;border-bottom:1px solid var(--line);display:flex;gap:14px;align-items:center;flex-wrap:wrap}
header h1{font-size:15px;margin:0 8px 0 0}header select{padding:4px 6px;border:1px solid var(--line);border-radius:6px;background:#fff;max-width:260px}header label{color:var(--muted);font-size:13px;display:flex;gap:5px;align-items:center}
input[type=search]{padding:5px 8px;border:1px solid var(--line);border-radius:6px;width:200px;background:#fff}
#graph{position:relative;overflow:hidden;min-height:0}aside{min-height:0}svg{width:100%;height:100%}
aside{border-left:1px solid var(--line);padding:14px 16px;overflow:auto;background:#fff}
aside h2{font-size:17px;margin:0 0 4px}.tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:10px;border:1px solid var(--line);color:var(--muted);margin:0 4px 4px 0}
blockquote{margin:8px 0;padding:8px 10px;border-left:3px solid var(--accent);background:#f5f7fa;font-size:13px}
.cite{font-size:12.5px;color:#374151;margin:4px 0 12px}.muted{color:var(--muted);font-size:12.5px}
.legend{font-size:12px;color:var(--muted)}.legend span{margin-right:10px}.tag.accepted{color:var(--accent);border-color:var(--accent)}.tag.rejected{text-decoration:line-through}.sw{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:4px;vertical-align:-1px}
a{color:var(--accent)}ul{padding-left:18px;margin:4px 0}
</style></head><body>
<header><h1>R3 concept graph</h1>
<input type="search" id="q" placeholder="Find a concept…">
<label><input type="checkbox" id="onlyDefines"> full definitions only</label>
<label><input type="checkbox" id="showOpen" checked> open or deferred</label>
<label><input type="checkbox" id="showRejected"> rejected</label>
<label><input type="checkbox" id="showAgent" checked> agent definitions</label>
<label><input type="checkbox" id="showRelated"> “related” links</label>
<label><input type="checkbox" id="showSources" checked> sources</label>
<select id="bySource" title="Show the concepts one reference defines"><option value="">all references</option></select>
<select id="byAuthor" title="Show the concepts an author's references define"><option value="">all authors</option></select>
<span class="legend"><span><i class="sw" style="background:var(--accent)"></i>accepted</span><span><i class="sw" style="background:#fff;border:2px solid var(--accent)"></i>open or deferred</span><span><i class="sw" style="background:var(--rejected)"></i>rejected</span><span><i class="sw" style="background:var(--src)"></i>source</span><span>→ narrower than (verifier; grey: by label) · ═ same · ┄ defined in</span></span>
<span class="muted" id="count"></span></header>
<div id="graph"><svg id="svg"></svg></div>
<aside id="panel"><p class="muted">Concepts show their latest review decision, and merged concepts appear as one. Rejected concepts and quotes are hidden until you tick “rejected”. Links between concepts are unreviewed. Click a concept to see its verbatim definitions, pages and full references; click a source to see the concepts it defines.</p></aside>
<script id="data" type="application/json">__DATA__</script>
<script>
// Self-contained: a small force layout, pan/zoom and drag, no external libraries (the page works offline).
const D=JSON.parse(document.getElementById('data').textContent);
const srcById=Object.fromEntries(D.sources.map(s=>['s:'+s.key,s]));
const conceptById=Object.fromEntries(D.concepts.map(c=>[c.id,c]));
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const NS='http://www.w3.org/2000/svg',svg=document.getElementById('svg');
const mk=(t,a)=>{const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);return e};
let view={x:0,y:0,k:1},root,nodes=[],links=[],raf=null;
const short=s=>{const a=s.authors||[];return a.length?a[0]+(a.length>2?' et al.':a.length===2?' & '+a[1]:'')+' '+(s.year||'n.d.'):s.key};
D.sources.sort((a,b)=>short(a).localeCompare(short(b)));
D.sources.forEach(s=>bySource.add(new Option(short(s)+' — '+String(s.title).slice(0,60),s.key)));
[...new Set(D.sources.flatMap(s=>s.authors||[]))].filter(Boolean).sort((a,b)=>a.localeCompare(b)).forEach(a=>byAuthor.add(new Option(a,a)));
if(byAuthor.options.length<2)byAuthor.style.display='none';
// The references in view: one reference, or every reference by one author; null means all of them.
function chosen(){if(bySource.value)return new Set([bySource.value]);
  if(byAuthor.value)return new Set(D.sources.filter(s=>(s.authors||[]).includes(byAuthor.value)).map(s=>s.key));return null}
function cite(s){return s.bib?s.bib:esc((s.authors||[]).join(', '))+' ('+esc(s.year||'n.d.')+'). '+esc(s.title)+'.'}
// The quotes in view: a rejected quote counts for nothing unless rejected items are shown.
const quotesOf=c=>c.definitions.filter(d=>showRejected.checked||d.status!=='rejected');
const statusOn=c=>c.status==='accepted'||(c.status==='rejected'?showRejected.checked:showOpen.checked);
const hasFull=c=>quotesOf(c).some(d=>d.strength==='defines');
const agentOnly=c=>quotesOf(c).every(d=>d.origin!=='local');
const matches=(d,q)=>[d.label,...(d.merged||[])].some(l=>l.toLowerCase().includes(q));
const STATUS={accepted:'accepted',rejected:'rejected',deferred:'deferred',candidate:'open',mixed:'mixed decisions'};
const statusTag=(s,by)=>`<span class="tag ${esc(s)}">${esc(STATUS[s]||s)}${by?' ('+esc(by)+' review)':''}</span>`;
const color=e=>e.kind==='defined_in'?'#c9b8a6':e.kind==='same'?'#2f5d8a':e.kind==='broader'?'#333':e.kind==='broader_label'?'#9aa0a8':'#c4c4c4';
function fit(W,H){if(!nodes.length)return;let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;for(const d of nodes){x0=Math.min(x0,d.x);y0=Math.min(y0,d.y);x1=Math.max(x1,d.x);y1=Math.max(y1,d.y)}
  const k=Math.min(4,.92*Math.min(W/(x1-x0+40),H/(y1-y0+40)));view={k,x:W/2-k*(x0+x1)/2,y:H/2-k*(y0+y1)/2};applyView()}
function applyView(){root.setAttribute('transform',`translate(${view.x},${view.y}) scale(${view.k})`)}
function layout(W,H){
  const n=nodes.length,idx=new Map(nodes.map((d,i)=>[d.id,i]));
  nodes.forEach((d,i)=>{if(d.x==null){const a=i*2.399963,r=12*Math.sqrt(i+1);d.x=W/2+r*Math.cos(a);d.y=H/2+r*Math.sin(a)}d.vx=0;d.vy=0});
  const deg=new Array(n).fill(0);links.forEach(e=>{deg[idx.get(e.source)]++;deg[idx.get(e.target)]++});
  const L=links.map(e=>{const i=idx.get(e.source),j=idx.get(e.target);return [i,j,e.kind==='defined_in'?55:34,(e.kind==='defined_in'?.5:.8)/Math.min(deg[i],deg[j]),deg[j]/(deg[i]+deg[j])]});
  let alpha=1,step=0;const cell=90;
  function tick(){
    const grid=new Map();
    nodes.forEach((d,i)=>{const k=(Math.floor(d.x/cell))+','+(Math.floor(d.y/cell));(grid.get(k)||grid.set(k,[]).get(k)).push(i)});
    for(let i=0;i<n;i++){const a=nodes[i],cx=Math.floor(a.x/cell),cy=Math.floor(a.y/cell),qa=a.type==='source'?2:1;
      for(let gx=cx-1;gx<=cx+1;gx++)for(let gy=cy-1;gy<=cy+1;gy++){const b=grid.get(gx+','+gy);if(!b)continue;
        for(const j of b){if(j<=i)continue;const o=nodes[j];let dx=a.x-o.x,dy=a.y-o.y,d2=dx*dx+dy*dy+.01;if(d2>cell*cell)continue;
          const f=alpha*60*qa*(o.type==='source'?2:1)/d2;a.vx+=dx*f;a.vy+=dy*f;o.vx-=dx*f;o.vy-=dy*f}}}
    for(const [i,j,len,k,bias] of L){const a=nodes[i],b=nodes[j];const dx=b.x-a.x,dy=b.y-a.y,d=Math.sqrt(dx*dx+dy*dy)||1,f=(d-len)/d*k*alpha;a.vx+=dx*f*bias;a.vy+=dy*f*bias;b.vx-=dx*f*(1-bias);b.vy-=dy*f*(1-bias)}
    for(const d of nodes){d.vx+=(W/2-d.x)*.012*alpha;d.vy+=(H/2-d.y)*.012*alpha;const v=Math.hypot(d.vx,d.vy);if(v>25){d.vx*=25/v;d.vy*=25/v}if(!d.fixed){d.x+=d.vx;d.y+=d.vy}d.vx*=.6;d.vy*=.6}
    alpha*=.99;step++;
  }
  function frame(){for(let t=0;t<6;t++)tick();draw();if(alpha>.02)raf=requestAnimationFrame(frame);else fit(W,H)}
  if(raf)cancelAnimationFrame(raf);frame();
}
let lineEls=[],nodeEls=[];
function draw(){lineEls.forEach(([el,e])=>{const a=e.s,b=e.t;el.setAttribute('x1',a.x);el.setAttribute('y1',a.y);el.setAttribute('x2',b.x);el.setAttribute('y2',b.y)});
  nodeEls.forEach(([el,d])=>el.setAttribute('transform',`translate(${d.x},${d.y})`))}
function render(){
  const onlyDef=onlyDefines.checked,agent=showAgent.checked,rel=showRelated.checked,srcs=showSources.checked,q=document.getElementById('q').value.trim().toLowerCase();
  const only=chosen(),inView=c=>!only||quotesOf(c).some(d=>only.has(d.source)&&(agent||d.origin==='local'));
  const cs=D.concepts.filter(c=>statusOn(c)&&quotesOf(c).length&&(agent||!agentOnly(c))&&(!onlyDef||hasFull(c))&&inView(c)),ids=new Set(cs.map(c=>c.id));
  let es=D.edges.filter(e=>ids.has(e.source)&&(e.kind==='defined_in'?srcs&&(agent||e.origin==='local')&&(showRejected.checked||e.status!=='rejected'):ids.has(e.target))&&(rel||e.kind!=='related'));
  const used=new Set(es.filter(e=>e.kind==='defined_in').map(e=>e.target));
  nodes=cs.map(c=>Object.assign(c,{type:'concept'})).concat(srcs?D.sources.filter(s=>used.has('s:'+s.key)).map(s=>Object.assign(s,{id:'s:'+s.key,type:'source',label:short(s)})):[]);
  const byId=new Map(nodes.map(d=>[d.id,d]));links=es.filter(e=>byId.has(e.target));
  document.getElementById('count').textContent=(only?only.size+' reference(s) chosen · ':'')+cs.length+' concepts · '+(nodes.length-cs.length)+' sources · '+links.filter(e=>e.kind!=='defined_in').length+' concept links';
  svg.innerHTML='';const defs=mk('defs',{});const m=mk('marker',{id:'arr',viewBox:'0 -4 8 8',refX:14,markerWidth:6,markerHeight:6,orient:'auto'});m.appendChild(mk('path',{d:'M0,-4L8,0L0,4',fill:'#555'}));defs.appendChild(m);svg.appendChild(defs);
  root=mk('g',{});svg.appendChild(root);applyView();
  const lg=mk('g',{}),ng=mk('g',{});root.appendChild(lg);root.appendChild(ng);
  lineEls=links.map(e=>{const el=mk('line',{stroke:color(e),'stroke-width':e.kind==='same'?2.5:e.kind==='broader'?1.5:e.kind==='broader_label'?1:.7});
    if(e.kind==='defined_in')el.setAttribute('stroke-dasharray','2,3');if(e.kind==='related')el.setAttribute('stroke-dasharray','4,3');if(e.kind==='broader'||e.kind==='broader_label')el.setAttribute('marker-end','url(#arr)');
    lg.appendChild(el);return [el,{s:byId.get(e.source),t:byId.get(e.target)}]});
  nodeEls=nodes.map(d=>{const g=mk('g',{style:'cursor:pointer'}),hit=!q||matches(d,q);
    g.appendChild(mk('circle',{r:d.type==='source'?9:hasFull(d)?5.5:4,fill:d.type==='source'?'#a0522d':d.status==='accepted'?'#2f5d8a':d.status==='rejected'?'#a3a3a3':'#fff',stroke:d.type==='source'||d.status==='accepted'||d.status==='rejected'?'#fff':'#2f5d8a','stroke-width':d.type==='source'||d.status==='accepted'||d.status==='rejected'?1:2,opacity:hit?1:.15}));
    const t=mk('text',{x:8,y:4,'font-size':d.type==='source'?11:10,fill:d.type==='source'?'#a0522d':'#333',opacity:hit?(q||d.type==='source'||view.k>1.6?1:.75):0,'pointer-events':'none'});t.textContent=d.label;g.appendChild(t);
    g.addEventListener('mousedown',ev=>startDrag(ev,d));g.addEventListener('click',ev=>{ev.stopPropagation();show(d)});ng.appendChild(g);return [g,d]});
  const r=document.getElementById('graph').getBoundingClientRect();layout(r.width,r.height);
}
let drag=null;
function pt(ev){const r=svg.getBoundingClientRect();return {x:(ev.clientX-r.left-view.x)/view.k,y:(ev.clientY-r.top-view.y)/view.k}}
function startDrag(ev,d){ev.stopPropagation();drag={d,moved:false};d.fixed=true}
svg.addEventListener('mousedown',ev=>{drag={pan:true,x:ev.clientX,y:ev.clientY,vx:view.x,vy:view.y}});
window.addEventListener('mousemove',ev=>{if(!drag)return;if(drag.pan){view.x=drag.vx+ev.clientX-drag.x;view.y=drag.vy+ev.clientY-drag.y;applyView()}else{const p=pt(ev);drag.d.x=p.x;drag.d.y=p.y;drag.moved=true;draw()}});
window.addEventListener('mouseup',()=>{if(drag&&drag.d)drag.d.fixed=false;drag=null});
svg.addEventListener('wheel',ev=>{ev.preventDefault();const r=svg.getBoundingClientRect(),mx=ev.clientX-r.left,my=ev.clientY-r.top,k=Math.min(6,Math.max(.15,view.k*(ev.deltaY<0?1.15:1/1.15)));
  view.x=mx-(mx-view.x)*k/view.k;view.y=my-(my-view.y)*k/view.k;view.k=k;applyView();
  nodeEls.forEach(([g,d])=>{const t=g.lastChild,q=document.getElementById('q').value.trim();if(t.getAttribute('opacity')!=='0'||!q)t.setAttribute('opacity',(q&&!matches(d,q.toLowerCase()))?0:(q||d.type==='source'||k>1.6?1:.75))})},{passive:false});
function show(d){
  const p=document.getElementById('panel');
  if(d.type==='source'){
    const here=D.edges.filter(e=>e.kind==='defined_in'&&e.target===d.id&&(showRejected.checked||e.status!=='rejected')).map(e=>conceptById[e.source]).filter(c=>c&&statusOn(c));
    p.innerHTML=`<h2>${esc(d.key)}</h2><div class="cite">${cite(d)}</div><p><a href="#" onclick="bySource.value='${esc(d.key)}';byAuthor.value='';render();return false">Show only this reference</a> · <a href="zotero://select/library/items/${esc(d.key)}">Open in Zotero</a></p><p class="muted">${new Set(here.map(c=>c.label)).size} concepts defined here</p><ul>${[...new Set(here.map(c=>c.label))].sort().map(l=>`<li>${esc(l)}</li>`).join('')}</ul>`;return}
  const rel=D.edges.filter(e=>e.kind!=='defined_in'&&(e.source===d.id||e.target===d.id)).map(e=>{const o=e.source===d.id?e.target:e.source,c=conceptById[o];if(!c||!statusOn(c))return '';
    const dir=(e.kind==='broader'||e.kind==='broader_label')?(e.source===d.id?'narrower than':'broader than')+(e.kind==='broader_label'?' (by label)':''):e.kind==='same'?'possibly the same as':'related to';
    return `<li>${dir} <b>${esc(c.label)}</b></li>`}).join('');
  const shown=quotesOf(d),hidden=d.definitions.length-shown.length;
  p.innerHTML=`<h2>${esc(d.label)}</h2>${statusTag(d.status,d.reviewer)}<span class="tag">in ${new Set(shown.map(x=>x.source)).size} source(s)</span>`+
    (d.merged.length?`<p class="muted">Merged into this concept: ${d.merged.map(l=>`<b>${esc(l)}</b>`).join(', ')}</p>`:'')+
    shown.map(x=>{const s=srcById['s:'+x.source]||{key:x.source,title:x.source};return `<blockquote>${esc(x.quote)}</blockquote>${statusTag(x.status)}<span class="tag">${esc(x.strength)}</span>${x.from?`<span class="tag">from “${esc(x.from)}”</span>`:''}${x.skipped?`<div class="cite">Runs onto the next page; left out at the page break: ${x.skipped.map(esc).join(' | ')}</div>`:''}${(x.found_by||[x.origin]).map(o=>`<span class="tag">${o==='local'?'local pipeline':o==='owner'?'owner quote':'agent'}</span>`).join('')}${x.grade?`<span class="tag">judge: ${esc(x.grade)}</span>`:''}<div class="cite">${cite(s)} ${x.page?'p. '+esc(x.page):''} · <a href="${esc(x.zotero||'zotero://select/library/items/'+x.source)}">${x.zotero_at==='quote'?'Open at the quote in Zotero':x.zotero_at==='page'?'Open the page in Zotero':'Zotero'}</a></div>`}).join('')+
    (hidden?`<p class="muted">${hidden} rejected quote(s) hidden.</p>`:'')+
    (rel?`<p class="muted">Links (unreviewed):</p><ul>${rel}</ul>`:'')+
    `<p class="muted">Quotes are verbatim and aligned by code with the source text. “Partial” definitions describe rather than define.</p>`;
}
['onlyDefines','showOpen','showRejected','showAgent','showRelated','showSources'].forEach(i=>document.getElementById(i).addEventListener('change',render));
bySource.addEventListener('change',()=>{if(bySource.value)byAuthor.value='';render()});
byAuthor.addEventListener('change',()=>{if(byAuthor.value)bySource.value='';render()});
document.getElementById('q').addEventListener('input',render);
render();
</script></body></html>
"""


def render_page(graph: dict) -> str:
    data = json.dumps(graph, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.replace("__DATA__", data)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m corpus.concept_graph", description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--extra", help="JSON list of extra concepts (e.g. the D-067 agent pilot)")
    parser.add_argument("--zotero", action="store_true", help="fetch APA citations from the local Zotero API")
    args = parser.parse_args(argv)
    db = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    extra = json.loads(Path(args.extra).read_text(encoding="utf-8")) if args.extra else []
    graph = build_graph(db, extra, zotero=args.zotero)
    Path(args.out).write_text(render_page(graph), encoding="utf-8")
    status = [c["status"] for c in graph["concepts"]]
    print(json.dumps({"concepts": len(status), "status": {s: status.count(s) for s in sorted(set(status))},
                      "merged_in": sum(len(c["merged"]) for c in graph["concepts"]), "sources": len(graph["sources"]),
                      "edges": {k: sum(e["kind"] == k for e in graph["edges"]) for k in
                                ("defined_in", "same", "broader", "broader_label", "related")}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
