#!/usr/bin/env python3
"""Impact analysis over the ADS impact graph (typed links and structural edges).

Reads ads-namespace.json: every ADS model element that participates in a
cross-concern relationship, in one namespace, with the edges between them.
Impact analysis is then a breadth-first traversal -- no tooling required.

By default the traversal follows every edge in both directions and returns
everything the graph records as connected to the change (profile "all"). A
profile restricts it to the relationships along which one kind of change
propagates: "value" follows a changed attribute value through its bindings to
the simulation that uses it, then to the Solution citing that simulation and
up to the claims it supports; "evidence" follows a revised evidence item to
the Solutions citing it and up to their claims.

  ./impact.py dryerA                 # closure, grouped by depth
  ./impact.py dryerA --depth 2       # bounded
  ./impact.py dryerA --to G1         # shortest path, hop by hop
  ./impact.py changeoverPeriod --profile value   # follow a changed value
  ./impact.py "FMEDA row 11" --profile evidence  # follow revised evidence
  ./impact.py --roles                # edge counts by relationship role
  ./impact.py --list requirements    # what is in the namespace
  ./impact.py --stats                # counts, by concern and edge kind
"""
import json, argparse, collections, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))

def load(path=None):
    with open(path or os.path.join(HERE, "ads-namespace.json")) as f:
        return json.load(f)

def index(ns):
    node = {n["id"]: n for n in ns["nodes"]}
    adj = collections.defaultdict(list)
    for e in ns["edges"]:
        adj[e["source"]].append((e["target"], e["kind"], e.get("name")))
        adj[e["target"]].append((e["source"], e["kind"], e.get("name")))
    return node, adj

def role(e, node):
    """Classify an edge by the relationship it records (the roles of Table 1).

    Typed links are classified by relation label and endpoint classes,
    structural edges by their kind.
    """
    k = e["kind"]
    if k != "traceability":
        return {"gsn-SupportedBy": "supported-by", "gsn-InContextOf": "in-context-of",
                "twin-binding": "binding", "parameter-of": "parameter",
                "attribute-of": "attribute", "fta-input": "fault-tree",
                "fta-output": "fault-tree", "fta-fmeda": "event-row"}.get(k, k)
    rel = e.get("relation")
    s, t = node[e["source"]], node[e["target"]]
    if rel == "binds":
        return "binding"
    if rel == "analyses":
        return "analysis"
    if rel in ("challenges", "realises"):
        return rel
    if s["kind"] == "Solution":
        return "evidential"
    if s["kind"] == "Goal":
        return "contextual"
    if s["kind"] == "Assumption":
        return "scope"
    if s["kind"] == "TwinPart":
        return "part-mapping"
    if s["concern"] == "design" and t["concern"] == "requirements":
        return "satisfaction"
    if s["concern"] == "design" and t["concern"] == "executable-evidence":
        return "verification"
    return "other"

# Which relationships a change follows, and in which direction. "fwd" follows
# an edge from source to target, "back" from target to source. Directions refer
# to how the edges are stored: a Solution is the source of its evidential
# links, a Goal or Strategy the source of its SupportedBy edges, a simulation
# parameter the source of its binding and of its parameter-of edge.
PROFILES = {
    # every edge, both directions: the closure reported in the article
    "all": None,
    # a changed attribute value: the parameters and signals bound to it, the
    # model each parameter belongs to, the Solutions citing that model, and
    # the claims those Solutions support
    "value": {"binding": {"fwd", "back"}, "parameter": {"fwd"},
              "evidential": {"back"}, "supported-by": {"back"}},
    # a revised evidence item (an FMEDA row, a fault-tree event, a model):
    # the Solutions citing it and the claims above them
    "evidence": {"evidential": {"back"}, "supported-by": {"back"}},
}

def restrict(ns, node, profile):
    """Adjacency containing only the traversals the profile allows."""
    allowed = PROFILES[profile]
    adj = collections.defaultdict(list)
    for e in ns["edges"]:
        r = role(e, node) if allowed is not None else None
        if allowed is None or "fwd" in allowed.get(r, ()):
            adj[e["source"]].append((e["target"], e["kind"], e.get("name")))
        if allowed is None or "back" in allowed.get(r, ()):
            adj[e["target"]].append((e["source"], e["kind"], e.get("name")))
    return adj

def resolve(node, query):
    """Accept an id, a label, or a short name.

    Requirements are labelled by their declaredName (dischargeLimit) but cited
    in the article by their short name (REQ-TRIT-014), so both must resolve or
    a reader cannot reproduce the published traversals.
    """
    if query in node:
        return query
    for key in ("label", "shortName"):
        exact = [i for i, n in node.items() if n.get(key) == query]
        if len(exact) == 1:
            return exact[0]
        if len(exact) > 1:
            raise SystemExit("ambiguous: %r matches %d elements" % (query, len(exact)))
    lowered = query.lower()
    for key in ("label", "shortName"):
        loose = [i for i, n in node.items() if (n.get(key) or "").lower() == lowered]
        if len(loose) == 1:
            return loose[0]
        if len(loose) > 1:
            raise SystemExit("ambiguous: %r matches %d elements" % (query, len(loose)))
    raise SystemExit("no element with id, label or short name %r" % query)

def show(n):
    name = n.get("label") or n["id"]
    if n.get("shortName"):
        name = "%s (%s)" % (name, n["shortName"])
    return "%-38s %-20s %s" % (name, n["concern"], (n.get("text") or "")[:46])

def impact(node, adj, start, max_depth=None):
    """Breadth-first closure. Returns [(depth, id, via_kind), ...]."""
    seen, frontier, out, depth = {start}, [start], [], 0
    while frontier and (max_depth is None or depth < max_depth):
        depth += 1
        nxt = []
        for u in frontier:
            for v, kind, _ in sorted(adj[u]):
                if v not in seen:
                    seen.add(v); nxt.append(v); out.append((depth, v, kind))
        frontier = nxt
    return out

def path(node, adj, start, target):
    prev = {start: None}
    q = collections.deque([start])
    while q:
        u = q.popleft()
        if u == target:
            break
        for v, kind, name in adj[u]:
            if v not in prev:
                prev[v] = (u, kind, name); q.append(v)
    if target not in prev:
        return None
    out, cur = [], target
    while prev[cur]:
        u, kind, name = prev[cur]
        out.append((cur, kind, name)); cur = u
    return list(reversed(out))

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("element", nargs="?", help="id or label to start from")
    ap.add_argument("--depth", type=int, help="bound the traversal")
    ap.add_argument("--to", help="shortest path to this element")
    ap.add_argument("--list", metavar="CONCERN", help="list elements in a concern")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--profile", choices=sorted(PROFILES), default="all",
                    help="relationships to follow (default: all, in both directions)")
    ap.add_argument("--roles", action="store_true", help="edge counts by relationship role")
    ap.add_argument("--namespace", help="path to ads-namespace.json")
    a = ap.parse_args()
    ns = load(a.namespace)
    node, adj = index(ns)
    if a.profile != "all":
        adj = restrict(ns, node, a.profile)

    if a.roles:
        for r, k in collections.Counter(role(e, node) for e in ns["edges"]).most_common():
            print("  %-16s %3d" % (r, k))
        return

    if a.stats:
        print("%d elements, %d edges, one identity space\n" % (len(ns["nodes"]), len(ns["edges"])))
        print("by concern:")
        for c, k in collections.Counter(n["concern"] for n in ns["nodes"]).most_common():
            print("  %-18s %3d" % (c, k))
        print("\nby edge kind:")
        for c, k in collections.Counter(e["kind"] for e in ns["edges"]).most_common():
            print("  %-18s %3d" % (c, k))
        return

    if a.list:
        for n in sorted(ns["nodes"], key=lambda x: str(x.get("label"))):
            if n["concern"] == a.list:
                print(" ", show(n))
        return

    if not a.element:
        ap.error("give an element, or --list / --stats / --roles")
    start = resolve(node, a.element)

    if a.to:
        target = resolve(node, a.to)
        p = path(node, adj, start, target)
        if not p:
            print("%s does not reach %s" % (node[start].get("label"), node[target].get("label"))); return
        print("%s" % node[start].get("label"))
        for i, (v, kind, name) in enumerate(p, 1):
            print("  %d. -[%s%s]-> %s" % (i, kind, "/" + name if name else "", node[v].get("label") or v))
        return

    hits = impact(node, adj, start, a.depth)
    print("impact of changing %s (%s)%s\n" % (node[start].get("label"), node[start]["concern"],
          "" if a.profile == "all" else ", profile " + a.profile))
    for d in sorted({h[0] for h in hits}):
        at = [h for h in hits if h[0] == d]
        print("depth %d  (%d)" % (d, len(at)))
        for _, v, kind in sorted(at, key=lambda h: str(node[h[1]].get("label"))):
            print("    %-14s %s" % (kind, show(node[v])))
    print("\n%d elements across %d concerns" %
          (len(hits), len({node[v]["concern"] for _, v, _ in hits})))

if __name__ == "__main__":
    main()
