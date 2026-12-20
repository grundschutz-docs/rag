#!/usr/bin/env python3
"""
Reads the Grundschutz++ resolved OSCAL catalog and writes one JSON object
per control to data/grundschutzpp-controls.jsonl -- plain text + metadata,
no embeddings. Mirrors the accessor logic in grundschutz-docs/docs'
scripts/generate_docs.py (same OSCAL field names), but returns data instead
of rendering MDX.

The BSI's files come from a state released by grundschutz-docs/catalog
(folder conformance/states/freigabe/, set GRUNDSCHUTZPP_FREIGABE to read
another checkout), only those listed in freigabe-bedarf.json, each checked
by reader/read_freigabe.py. Every record names the released state.

Pure stdlib, no dependencies -- only needed if you want to regenerate the
export yourself; the committed data/grundschutzpp-controls.jsonl is kept
in sync hourly by .github/workflows/export.yml.

    python3 export.py
"""
import copy
import csv
import hashlib
import io
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "reader"))
import read_freigabe  # noqa: E402  (copy of grundschutz-docs/catalog's reader, Apache-2.0)

REPO_ROOT = Path(__file__).resolve().parent
SIBLING_ROOT = REPO_ROOT.parent  # same layout as the organisation's other repositories: catalog checked out next to this one

# The BSI's files are read only from a state released by grundschutz-docs/catalog (its ADR 0005), and only the files
# listed in freigabe-bedarf.json, each checked for size and SHA-256 by reader/read_freigabe.py (its ADR 0006).
DEFAULT_FREIGABE_DIR = SIBLING_ROOT / "Grundschutz-Catalog" / "conformance" / "states" / "freigabe"
DEFAULT_BAUSTEINE_LINKS_FILE = REPO_ROOT / "data" / "bsi-kompendium-2023-bausteine.json"
DEFAULT_OUT_FILE = REPO_ROOT / "data" / "grundschutzpp-controls.jsonl"

FREIGABE_DIR = Path(os.environ.get("GRUNDSCHUTZPP_FREIGABE", DEFAULT_FREIGABE_DIR))
NEED_FILE = REPO_ROOT / "freigabe-bedarf.json"
CATALOG_PATH = read_freigabe.CATALOG_PATH
MAPPING_PATH = read_freigabe.MAPPING_PATH
BASETHREATS_PATH = "documentation/namespaces/basethreats.csv"
TAGS_PATH = "documentation/namespaces/tags.csv"
BAUSTEINE_LINKS_FILE = Path(os.environ.get("BSI_BAUSTEINE_LINKS", DEFAULT_BAUSTEINE_LINKS_FILE))
OUT_FILE = Path(os.environ.get("GRUNDSCHUTZPP_RAG_OUT", DEFAULT_OUT_FILE))
SITE_URL = os.environ.get("SITE_URL", "https://grundschutz-docs.de").rstrip("/")

PARAM_RE = re.compile(r"\{\{\s*insert:\s*param,\s*([a-zA-Z0-9._-]+)\s*\}\}")

# Since the BSI state of 2026-12-18 (commit 6d4a2b8) the OSCAL "id" of groups and controls is "_<uuid>" and the readable
# identifier ("GC.1.1") sits in the prop "label". The readable form of every ID this export writes:
READABLE_CONTROL_ID = re.compile(r"[A-Z]+(?:\.[0-9]+)+")
READABLE_GROUP_ID = re.compile(r"[A-Z]+")
UUID_ID = re.compile(r"_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# An export with fewer records than this share of the file it replaces stops, see check_records().
MIN_SHARE_OF_PREVIOUS = 0.9

# Fingerprint (title + statement) per mapping target UUID, see check_mapping_uuids().
MAPPING_STATE_FILE = Path(os.environ.get("GRUNDSCHUTZPP_MAPPING_STATE", REPO_ROOT / "data" / "mapping-uuids.json"))
# Target IDs the mapping file names without a UUID and the catalog does not have. Any other target that
# cannot be matched by UUID stops the export.
KNOWN_TARGETS_WITHOUT_UUID = {"VRB.1.2"}

LICENSE_NOTICE = "CC BY-SA 4.0 © BSI-Bund"
CATALOG_REPO = "BSI-Bund/Stand-der-Technik-Bibliothek"


# --- OSCAL accessors -- same field names/semantics as generate_docs.py -----

def prop(node, name):
    for p in node.get("props", []):
        if p.get("name") == name:
            return p
    return None


def prop_value(node, name):
    p = prop(node, name)
    return p.get("value") if p else None


def part_text(control, name):
    for part in control.get("parts", []):
        if part.get("name") == name:
            return part.get("prose", "")
    return None


def part_prop_value(control, part_name, prop_name):
    for part in control.get("parts", []):
        if part.get("name") == part_name:
            for p in part.get("props", []):
                if p.get("name") == prop_name:
                    return p.get("value")
    return None


def substitute_params(text, params_by_id):
    # Unlike generate_docs.py's version, no MDX-escaping here -- this output
    # is plain text/JSON for embeddings, not MDX source.
    if not text:
        return text

    def repl(m):
        pid = m.group(1)
        label = params_by_id.get(pid, pid)
        return f"[{label}]"

    return PARAM_RE.sub(repl, text)


def build_params_index(catalog):
    index = {}

    def walk(node):
        for p in node.get("params", []):
            index[p["id"]] = p.get("label", p["id"])
        for c in node.get("controls", []):
            walk(c)
        for g in node.get("groups", []):
            walk(g)

    for g in catalog["groups"]:
        walk(g)
    return index


def collect_controls(node):
    """Every control node under a control or group node, recursive.

    Deliberately includes **every** node, not just leaves -- in this
    catalog, parent nodes carry their own meaningful `statement` too (see
    generate_docs.py's collect_controls() docstring: counted against the
    real catalog, all control nodes have their own statement+modal_verb,
    including the ones with sub-requirements). Filtering to leaves only
    would silently drop real MUSS/SOLLTE/KANN requirements.
    """
    for c in node.get("controls", []):
        yield c
        yield from collect_controls(c)
    for g in node.get("groups", []):
        yield from collect_controls(g)


# --- BSI format: readable identifier -------------------------------------------

def _nodes(node):
    """Every group and control under a catalog, group or control node, recursive."""
    for g in node.get("groups", []) or []:
        yield g
        yield from _nodes(g)
    for c in node.get("controls", []) or []:
        yield c
        yield from _nodes(c)


def normalize_bsi_format(catalog):
    """The catalog with the readable identifier as `id` of every group and control.

    In the format since 2026-12-18 the `id` is "_<uuid>" and the readable identifier is the prop `label`. Everything
    below (links, page addresses, the record's `id` and `source_url`) works on the readable one, so it is translated
    once, here. A catalog in the old format comes back unchanged (the same object). Parameters keep "_<uuid>": no
    record shows it, and the placeholders in the texts point at exactly that ID.

    Stops instead of guessing: a node without exactly one label, an `id` that is not "_" + `alt-identifier`, an
    identifier that occurs twice, or a mix of both formats. The same rule the generator of grundschutz-docs/docs
    follows (normalisiere_bsi_format); until both read one shared source, change them together.
    """
    nodes = list(_nodes(catalog))
    if not any(UUID_ID.fullmatch(str(n.get("id"))) for n in nodes):
        return catalog
    problems, seen = [], {}
    result = copy.deepcopy(catalog)
    for node in _nodes(result):
        labels = [p.get("value") for p in node.get("props", []) or [] if p.get("name") == "label"]
        uuid = prop_value(node, "alt-identifier")
        if len(labels) != 1 or not labels[0]:
            problems.append(f"{node.get('id')}: not exactly one label")
            continue
        if node.get("id") != f"_{uuid}" or not UUID_ID.fullmatch(str(node.get("id"))):
            problems.append(f"{node.get('id')} ({labels[0]}): id is not _<alt-identifier>")
            continue
        if labels[0] in seen:
            problems.append(f"{labels[0]}: occurs twice ({seen[labels[0]]} and {node['id']})")
            continue
        seen[labels[0]] = node["id"]
        node["id"] = labels[0]
    if problems:
        raise SystemExit(
            f"Catalog in the format with _<uuid> as id cannot be translated safely ({len(problems)} problems):\n  - "
            + "\n  - ".join(problems[:12])
        )
    return result


def check_records(records, previous_count=None):
    """Stops before anything is written if the records do not look like a catalog export.

    The export once ran through a change of the BSI's format and wrote `_<uuid>` as every ID, a text that starts with
    it and links that do not exist, with no check noticing. These are the properties a reader of the file relies on.
    """
    problems, ids, uuids = [], set(), set()
    for r in records:
        i = r.get("id")
        if not isinstance(i, str) or not READABLE_CONTROL_ID.fullmatch(i):
            problems.append(f"id {i!r} is not a readable identifier")
            continue
        if i in ids:
            problems.append(f"{i}: id occurs twice")
        ids.add(i)
        u = r.get("uuid")
        if not u:
            problems.append(f"{i}: no uuid")
        elif u in uuids:
            problems.append(f"{i}: uuid {u} occurs twice")
        uuids.add(u)
        if not READABLE_GROUP_ID.fullmatch(str(r.get("group_id"))):
            problems.append(f"{i}: group_id {r.get('group_id')!r} is not a readable identifier")
        if not str(r.get("text", "")).startswith(f"{i} – "):
            problems.append(f"{i}: text does not start with the identifier")
        url = r.get("source_url") or ""
        if not re.fullmatch(re.escape(SITE_URL) + r"/grundschutzpp/[a-z]+/#" + re.escape(i), url):
            problems.append(f"{i}: source_url {url!r} has not the form <site>/grundschutzpp/<group>/#<id>")
    if previous_count and len(records) < MIN_SHARE_OF_PREVIOUS * previous_count:
        problems.append(f"{len(records)} records, the file it replaces has {previous_count}")
    if problems:
        raise SystemExit(
            f"Export stopped, nothing written ({len(problems)} problems):\n  - " + "\n  - ".join(problems[:12])
        )


def load_basethreats(data):
    """basethreats.csv from its checked bytes; newline="" as with open(), so the CSV module sees CRLF itself."""
    return {row["ID"]: row["Begriff"] for row in csv.DictReader(io.StringIO(data.decode("utf-8"), newline=""))}


def threats_for_control(control, basethreats_by_id):
    value = prop_value(control, "threats")
    if not value:
        return []
    ids = [t.strip() for t in value.split(",") if t.strip()]
    return [{"id": tid, "label": basethreats_by_id.get(tid)} for tid in ids]


def load_tags(data):
    return {row["Tag"]: row["Bedeutung"] for row in csv.DictReader(io.StringIO(data.decode("utf-8"), newline=""))}


# Same hand-curated synonym list as generate_docs.py's TAG_SYNONYMS, kept
# in sync manually -- small enough (~10 entries) that duplicating beats
# depending on the other repo's internals.
TAG_SYNONYMS = {
    "Lieferketten": "Lieferanten, Zulieferer, Dienstleister, Supply Chain",
    "Hochverfügbarkeit": "Ausfallsicherheit, Redundanz",
    "Password Policy": "Passwortrichtlinie, Passwortregeln",
    "Insider Threat": "interne Bedrohung, Innentäter",
    "Bring Your Own Device": "BYOD, private Geräte, eigene Geräte",
    "Compliance-Management": "Regelkonformität, Vorschrifteneinhaltung",
    "Physical Access Control": "Zutrittskontrolle, Gebäudesicherheit",
    "Advanced Persistent Threats (APT)": "gezielter Angriff, staatlich gesteuerter Angreifer",
    "Exit-Strategie": "Anbieterwechsel, Vendor Lock-in, Vertragsende Dienstleister",
    "Kompetenzmanagement": "Schulung, Weiterbildung, Qualifikation",
}


def tags_for_control(control, tags_by_id):
    value = prop_value(control, "tags")
    if not value:
        return []
    names = [t.strip() for t in value.split(",") if t.strip()]
    return [
        {"name": name, "hint": tags_by_id.get(name), "synonyms": TAG_SYNONYMS.get(name)}
        for name in names
    ]


def build_control_index(catalog):
    """control-id -> {group_id, group_title, slug} of the group page it lives on."""
    index = {}

    def walk(node, group_id, group_title, slug):
        for control in node.get("controls", []) or []:
            index[control["id"]] = {"group_id": group_id, "group_title": group_title, "slug": slug}
            walk(control, group_id, group_title, slug)

    for group in catalog.get("groups", []) or []:
        slug = group["id"].lower()
        walk(group, group["id"], group["title"], slug)
        for subgroup in group.get("groups", []) or []:
            walk(subgroup, group["id"], group["title"], slug)
    return index


def target_uuid(mapping):
    """Same property name as in the catalog. The mapping file called it oscal_uuid before version 2."""
    return next((p["value"] for p in mapping["targets"][0].get("props", []) if p.get("name") == "alt-identifier"), None)


def mapping_entries(mapping_data):
    for group in mapping_data["mapping-collection"]["mappings"]:
        for m in group.get("maps", []):
            if m.get("sources") and m.get("targets") and m.get("relationship"):
                yield m


def build_predecessor_index(mapping_data, catalog):
    """current control ID -> [(old ID, relationship)].

    Targets are matched by UUID (alt-identifier in both files), never by
    ID: the BSI reassigned IDs after the mapping file was created, so the same ID can now name a
    different requirement.
    """
    # Only controls that have a UUID: otherwise a control without one would sit under the key None, and every
    # mapping target without a UUID (16 for VRB.1.2 today) would silently attach to it.
    id_by_uuid = {
        uuid: c["id"]
        for g in catalog["groups"]
        for c in collect_controls(g)
        if (uuid := prop_value(c, "alt-identifier"))
    }
    index, unmatched = {}, set()
    for m in mapping_entries(mapping_data):
        uuid = target_uuid(m)
        new_id = id_by_uuid.get(uuid)
        if new_id is None:
            named = m["targets"][0].get("id-ref")
            known = uuid is None and named in KNOWN_TARGETS_WITHOUT_UUID and named not in id_by_uuid.values()
            if not known:
                unmatched.add((named, uuid or "no UUID"))
            continue
        index.setdefault(new_id, []).append((m["sources"][0]["id-ref"], m["relationship"]))
    if unmatched:
        listed = ", ".join(f"{i} ({u})" for i, u in sorted(unmatched)[:10])
        raise SystemExit(f"Mapping: {len(unmatched)} targets cannot be matched by UUID: {listed}")
    return index


def check_mapping_uuids(mapping_data, catalog, state_file):
    """Stops if the title and statement of a mapping target now appear under a different UUID.

    The UUID would then no longer name the same requirement. The state file is only rewritten
    after the check passes.
    """
    targets = {target_uuid(m) for m in mapping_entries(mapping_data)} - {None}
    prints = {}
    for group in catalog["groups"]:
        for c in collect_controls(group):
            content = c.get("title", "") + "\n" + PARAM_RE.sub("", part_text(c, "statement") or "")
            uuid = prop_value(c, "alt-identifier")
            if uuid:
                prints[uuid] = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    if state_file.exists():
        now = {}
        for uuid, fingerprint in prints.items():
            now.setdefault(fingerprint, set()).add(uuid)
        moved = sorted(u for u, f in json.loads(state_file.read_text()).items() if now.get(f) and u not in now[f])
        if moved:
            raise SystemExit(
                f"Mapping: content of {len(moved)} targets now appears under a different UUID: "
                f"{', '.join(moved[:10])}. Review, then delete {state_file.name} and export again."
            )
    state = {u: prints[u] for u in sorted(t for t in targets if t in prints)}
    state_file.write_text(json.dumps(state, indent="\t") + "\n")


def baustein_id_from_itgs_id(itgs_id):
    m = re.match(r"^([A-Z]+(?:\.[0-9]+)+)\.A", itgs_id)
    return m.group(1) if m else None


def predecessors_for_control(control_id, predecessor_index, baustein_links):
    """Old-Kompendium predecessor relationships: IDs/relationship/PDF link only --
    never the old Kompendium's full text (unclear license, see
    grundschutz-docs/docs' adr/0005-vorgaenger-anforderung-alt-neu.md)."""
    entries = predecessor_index.get(control_id)
    if not entries:
        return []
    result = []
    for old_id, rel in entries:
        baustein_id = baustein_id_from_itgs_id(old_id)
        link = baustein_links.get(baustein_id) if baustein_id else None
        result.append({"old_id": old_id, "relationship": rel, "pdf_url": link})
    return result


def catalog_source(catalog):
    meta = catalog.get("metadata") or {}
    doc_ids = meta.get("document-ids") or []
    return {
        "title": meta.get("title") or "Anwenderkatalog Grundschutz++",
        "version": (meta.get("version") or "")[:10],
        "document_id": doc_ids[0].get("identifier") if doc_ids else None,
    }


def build_text(control_id, title, modal_verb, statement, guidance):
    parts = [f"{control_id} – {title}"]
    if modal_verb:
        parts.append(modal_verb)
    if statement:
        parts.append(statement)
    if guidance:
        parts.append(guidance)
    return "\n\n".join(parts)


def build_record(control, control_index, params_by_id, basethreats_by_id, tags_by_id, predecessor_index, baustein_links, generated_at,
                 herkunft=None):
    control_id = control["id"]
    title = control.get("title", "")
    modal_verb = part_prop_value(control, "statement", "modal_verb")
    statement = substitute_params(part_text(control, "statement"), params_by_id)
    guidance = substitute_params(part_text(control, "guidance"), params_by_id)
    loc = control_index.get(control_id, {})
    group_id = loc.get("group_id")
    group_title = loc.get("group_title")
    slug = loc.get("slug")

    return {
        "id": control_id,
        # The BSI's permanent identifier. IDs have been reassigned, the UUID is how to notice.
        "uuid": prop_value(control, "alt-identifier"),
        "title": title,
        "group_id": group_id,
        "group_title": group_title,
        "modal_verb": modal_verb,
        "sec_level": prop_value(control, "sec_level"),
        "effort_level": prop_value(control, "effort_level"),
        "tags": tags_for_control(control, tags_by_id),
        "threats": threats_for_control(control, basethreats_by_id),
        "predecessors": predecessors_for_control(control_id, predecessor_index, baustein_links),
        "statement": statement,
        "guidance": guidance,
        "text": build_text(control_id, title, modal_verb, statement, guidance),
        "source_url": f"{SITE_URL}/grundschutzpp/{slug}/#{control_id}" if slug else None,
        "license": LICENSE_NOTICE,
        "catalog_source": CATALOG_REPO,
        # The released state this record is derived from (catalog's specification freigabe-v1, section 7), and the
        # BSI commit and fact book fingerprint that anyone can recompute from the BSI's repository.
        "freigabe": (herkunft or {}).get("freigabe"),
        "bsi_commit": (herkunft or {}).get("bsi_commit"),
        "fb1": (herkunft or {}).get("fb1"),
        "generated_at": generated_at,
    }


def unchanged_generated_at(path, records):
    """generated_at of the existing file if its records, apart from generated_at, equal the new ones.

    The export ran daily and stamped every record with the time of the run, so each run rewrote all lines
    even when the catalog had not changed (December 2026: four bot commits in a row, generated_at the only
    difference). Keeping the old stamp for unchanged content leaves the file byte-identical, and the field
    now says when the content last changed.
    """
    if not path.exists():
        return None
    old = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    stamps = {r.pop("generated_at", None) for r in old}
    new = [{k: v for k, v in r.items() if k != "generated_at"} for r in records]
    return stamps.pop() if len(stamps) == 1 and old == new else None


# Variables of the time when the export read the BSI's repository directly. Ignoring them silently would let a local
# run read something else than the person setting them expects.
OLD_VARIABLES = ("GRUNDSCHUTZPP_CATALOG", "GRUNDSCHUTZPP_BASETHREATS", "GRUNDSCHUTZPP_TAGS", "GRUNDSCHUTZPP_MAPPING")


def read_released_state():
    """The files of freigabe-bedarf.json from the released state, checked, or stop without writing anything."""
    old = [v for v in OLD_VARIABLES if os.environ.get(v)]
    if old:
        raise SystemExit(f"Export stopped: {', '.join(old)} are no longer read. The export reads a released state of "
                         "grundschutz-docs/catalog; set GRUNDSCHUTZPP_FREIGABE to its folder (see .env.example).")
    try:
        return read_freigabe.read_state(str(FREIGABE_DIR), read_freigabe.read_need(str(NEED_FILE)))
    except read_freigabe.Refused as e:
        raise SystemExit(f"Export stopped, nothing written: the released state in {FREIGABE_DIR} was refused: {e}")


def export():
    state = read_released_state()
    herkunft = {"freigabe": state.kennung, "bsi_commit": state.bsi_commit, "fb1": state.fb1}
    data = json.loads(state.dateien[CATALOG_PATH].decode("utf-8"))
    catalog = normalize_bsi_format(data["catalog"])
    params_by_id = build_params_index(catalog)
    control_index = build_control_index(catalog)
    basethreats_by_id = load_basethreats(state.dateien[BASETHREATS_PATH])
    tags_by_id = load_tags(state.dateien[TAGS_PATH])
    mapping_data = json.loads(state.dateien[MAPPING_PATH].decode("utf-8"))
    check_mapping_uuids(mapping_data, catalog, MAPPING_STATE_FILE)
    predecessor_index = build_predecessor_index(mapping_data, catalog)
    baustein_links = json.loads(BAUSTEINE_LINKS_FILE.read_text())["bausteine"]
    records = [
        build_record(control, control_index, params_by_id, basethreats_by_id, tags_by_id, predecessor_index, baustein_links, None,
                     herkunft)
        for group in catalog.get("groups", [])
        for control in collect_controls(group)
    ]
    previous_count = sum(1 for line in OUT_FILE.read_text(encoding="utf-8").splitlines() if line.strip()) if OUT_FILE.exists() else None
    check_records(records, previous_count)
    generated_at = unchanged_generated_at(OUT_FILE, records) or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUT_FILE.open("w", encoding="utf-8") as f:
        for record in records:
            record["generated_at"] = generated_at
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    count = len(records)

    src = catalog_source(catalog)
    print(f"Wrote {count} controls to {OUT_FILE}")
    print(f"Catalog: {src['title']} ({src['version'] or 'no version'}, {src['document_id'] or 'no document id'})")
    print(f"Released state: {state.kennung} (BSI commit {state.bsi_commit}, {state.fb1})")
    return count


if __name__ == "__main__":
    export()
