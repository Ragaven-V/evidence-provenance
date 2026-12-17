"""Stand-alone verifier: needs only the exported bundle (public key, log, head, files)."""

import html
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

from .detect import ItemVerdict, Thresholds, analyze_entries
from .log import Entry, Finding, verify_entries, verify_head


@dataclass
class Report:
    station: str
    key_id: str
    entries: int
    head: Dict[str, Any]
    integrity_findings: List[Finding] = field(default_factory=list)
    items: List[ItemVerdict] = field(default_factory=list)
    record_findings: List[Finding] = field(default_factory=list)     # metadata and case checks (metadata.py, cases.py)
    metadata: List[Dict[str, Any]] = field(default_factory=list)
    cases: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    names: Dict[int, str] = field(default_factory=dict)              # entry number -> file name as logged (not verified)
    parents: Dict[int, str] = field(default_factory=dict)            # DERIVE entry number -> declared parent hash
    bundle: str = ""                                                 # where the bundle was read from (for pictures in the HTML report)

    @property
    def integrity_ok(self) -> bool:
        return not self.integrity_findings

    @property
    def flags(self) -> List[ItemVerdict]:
        return [i for i in self.items if i.flagged]

    def exit_code(self) -> int:
        """0 = clean, 1 = lineage, content or record flags, 2 = log integrity failure."""
        if not self.integrity_ok:
            return 2
        return 1 if self.flags or self.record_findings else 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "station": self.station,
            "key_id": self.key_id,
            "entries": self.entries,
            "head": self.head,
            "integrity_ok": self.integrity_ok,
            "integrity_findings": [f.to_dict() for f in self.integrity_findings],
            "flagged": len(self.flags),
            "items": [i.to_dict() for i in self.items],
            "record_findings": [f.to_dict() for f in self.record_findings],
            "metadata": self.metadata,
            "cases": self.cases,
            "names": {str(k): v for k, v in self.names.items()},
        }


def logged_name(v: Any) -> str:
    """A file name taken from a log, made safe to print (the log may come from anyone): printable characters only, 120 at most."""
    return "".join(c for c in v if c.isprintable())[:120] if isinstance(v, str) else ""


def verify_bundle(bundle, th: Thresholds = Thresholds()) -> Report:
    b = Path(bundle)
    meta = json.loads((b / "station.json").read_text())
    public_hex = meta["public_key"]
    head = json.loads((b / "head.json").read_text()) if (b / "head.json").exists() else None

    findings: List[Finding] = []
    entries: List[Entry] = []
    try:
        for line in (b / "log.jsonl").read_text().splitlines():
            if line.strip():
                entries.append(Entry.from_dict(json.loads(line)))
    except (json.JSONDecodeError, KeyError) as exc:
        findings.append(Finding("BAD_LOG_FILE", f"log file could not be parsed: {exc}"))

    findings += verify_entries(entries, public_hex)
    findings += verify_head(entries, head, public_hex)

    items: List[ItemVerdict] = []
    try:
        items = analyze_entries(entries, b / "evidence", th)
    except (KeyError, TypeError) as exc:
        findings.append(Finding("BAD_ENTRY_BODY", f"an entry body is malformed: {exc}"))

    from .cases import check_cases
    from .metadata import check_metadata

    record: List[Finding] = []
    md: List[Dict[str, Any]] = []
    cases: Dict[str, Dict[str, Any]] = {}
    try:
        md, f1 = check_metadata(entries, b / "evidence")
        cases, f2 = check_cases(entries)
        record = f1 + f2
    except (KeyError, TypeError, AttributeError) as exc:
        findings.append(Finding("BAD_ENTRY_BODY", f"a metadata or case entry is malformed: {exc}"))

    names = {e.seq: logged_name(e.body.get("name" if e.type == "COLLECT" else "child_name")) for e in entries if e.type in ("COLLECT", "DERIVE")}
    names = {k: v for k, v in names.items() if v}
    parents = {e.seq: e.body["parents"][0] for e in entries
               if e.type == "DERIVE" and isinstance(e.body.get("parents"), list) and len(e.body["parents"]) == 1 and isinstance(e.body["parents"][0], str)}
    return Report(meta["name"], meta["key_id"], len(entries), head or {}, findings, items, record, md, cases, names, parents, str(b))


def render_text(r: Report) -> str:
    lines = [
        f"Station {r.station} (key {r.key_id}), {r.entries} log entries",
        f"Signed head: size {r.head.get('size')}, root {str(r.head.get('root'))[:16]}...",
        "",
    ]
    if r.integrity_ok:
        lines.append("LOG INTEGRITY: OK (signatures, hash chain and signed head all verify)")
    else:
        lines.append(f"LOG INTEGRITY: FAILED ({len(r.integrity_findings)} findings)")
        for f in r.integrity_findings:
            where = f"entry {f.seq}" if f.seq is not None else "log"
            lines.append(f"  - {f.code} at {where}: {f.message}")
    lines += ["", "ITEMS:"]
    for i in r.items:
        mark = "FLAG" if i.flagged else "ok  "
        name = f' "{r.names[i.seq]}"' if i.seq in r.names else ""
        lines.append(f"  [{mark}] #{i.seq} {i.entry_type:<7} {i.item[:12]}{name}  {i.verdict}")
        for reason in i.reasons:
            lines.append(f"           {reason}")
        bbox = i.details.get("unexplained_bbox")
        if bbox:
            lines.append(f"           unexplained region (left, top, right, bottom): {bbox}")
    lines += _record_lines(r)
    extra = f"; {len(r.record_findings)} record findings" if r.record_findings else ""
    lines += ["", f"SUMMARY: {len(r.flags)} of {len(r.items)} items flagged{extra}; exit code {r.exit_code()}"]
    return "\n".join(lines)


def _meta_line(m: Dict[str, Any]) -> str:
    meta, ex = m["metadata"], m["metadata"].get("exif", {})
    if meta.get("kind") != "image":
        return "not an image"
    parts = [f"{meta.get('format')} {meta.get('width')}x{meta.get('height')}"]
    cam = " ".join(str(ex[k]) for k in ("make", "model") if k in ex)
    parts += [x for x in (cam, f"taken {ex['datetime_original']}" if "datetime_original" in ex else "",
                          f"software {ex['software']}" if "software" in ex else "",
                          "GPS present" if meta.get("gps_present") else "", "no EXIF" if not ex else "") if x]
    return ", ".join(parts)


def _record_lines(r: Report) -> List[str]:
    """Metadata, cases and their findings, as plain text lines (also used for the HTML report)."""
    lines: List[str] = []
    if r.metadata:
        lines += ["", "METADATA (what each file said about itself when it was logged):"]
        for m in r.metadata:
            name = f' "{r.names[m["seq"]]}"' if m["seq"] in r.names else ""
            lines.append(f"  #{m['seq']} {m['item'][:12]}{name}  {_meta_line(m)}")
            lines += [f"           note: {n}" for n in m.get("notes", [])]
    if r.cases:
        lines += ["", "CASES:"]
        for cid, c in r.cases.items():
            state = f"closed at entry {c['closed']}" if c["closed"] is not None else "open"
            lines.append(f"  {cid}: {c['title'] or '(no title)'}, {len(c['members'])} items, {state}, manifest {c['manifest'][:16]}...")
            for m in c["members"]:
                link = ""
                if m["parent"]:
                    link = f"  <- {m['parent'][:12]}" + ("" if m["parent_in_case"] else " (parent NOT in this case)")
                lines.append(f"      {m['item'][:12]}  {m['role']:<8} added at entry {m['added']}{link}")
    if r.record_findings:
        lines += ["", f"RECORD CHECKS: {len(r.record_findings)} findings"]
        for f in r.record_findings:
            where = f"entry {f.seq}" if f.seq is not None else "log"
            lines.append(f"  - {f.code} at {where}: {f.message}")
    return lines


def _record_html(r: Report) -> str:
    lines = _record_lines(r)
    if not lines:
        return ""
    cls = " class='flag'" if r.record_findings else ""
    return "<h2>Metadata, cases and record checks</h2><pre" + cls + ">" + html.escape("\n".join(lines).strip()) + "</pre>"


def render_html(r: Report, images: bool = True) -> str:
    """The report page; images=False leaves out the embedded pictures."""
    from .report_html import render

    return render(r, images)
