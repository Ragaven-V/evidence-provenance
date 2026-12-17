"""The HTML report: one self-contained page (no scripts, no network), readable on screen and in print.

Shows an overall status, counts, and one card per item with a small picture, a plain-language verdict and the
technical numbers. For a flagged edit it shows the parent next to the file with the unexplained region boxed.
Pictures are shrunk copies embedded in the page, and only if the stored file still matches its hash.
"""

import base64
import html
import io
from pathlib import Path
from typing import Any, Dict, Optional

from PIL import Image, ImageOps

from .crypto import sha256_file

E = html.escape
THUMB = 420

MEANING = {
    "OK_ORIGINAL": "Recorded as an original. No earlier copy of it was found in this log.",
    "LEGIT_DERIVATIVE": "Matches the edit that was declared, applied to its parent.",
    "SUSPECTED_MANIPULATION": "Differs from what the declared edit would produce. Something else was changed.",
    "EXACT_DUPLICATE": "The identical file was already recorded earlier in this log.",
    "DUPLICATE_SUBMISSION": "Looks like an earlier item, but no edit was declared.",
    "FALSE_LINEAGE_CLAIM": "Claims to come from the named parent, but does not look like it.",
    "ENCODER_DECLARATION_MISMATCH": "The declared tool settings do not match what the file shows.",
    "MISSING_PARENT": "Names a parent that is not an earlier item in this log.",
    "INVALID_DECLARATION": "The declaration cannot be checked (one parent is supported).",
    "FILE_MISSING": "The stored file is missing from the bundle.",
    "FILE_HASH_MISMATCH": "The stored file no longer matches its recorded hash.",
    "UNREADABLE_IMAGE": "The stored file could not be read as an image.",
}

CSS = """
:root{--bg:#f5f6f8;--card:#fff;--ink:#1c2430;--mute:#5c6776;--line:#dde1e7;--ok:#17803d;--okbg:#e6f5ec;--warn:#b42318;--warnbg:#fdecea;--accent:#2f5bd8;--code:#eef0f4}
@media (prefers-color-scheme:dark){:root{--bg:#12161c;--card:#1b212a;--ink:#e8ecf1;--mute:#9aa6b6;--line:#2c3542;--ok:#4cc28a;--okbg:#14301f;--warn:#ff8a80;--warnbg:#3a1a18;--accent:#8ab0ff;--code:#252d39}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:1040px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:34px 0 12px}
.sub{color:var(--mute);font-size:13px}code,.mono{font-family:ui-monospace,Consolas,monospace;font-size:12.5px;background:var(--code);padding:1px 6px;border-radius:5px}
.banner{margin:20px 0;padding:16px 20px;border-radius:12px;border:1px solid var(--line);display:flex;gap:14px;align-items:center}
.banner.ok{background:var(--okbg);border-color:var(--ok)}.banner.bad{background:var(--warnbg);border-color:var(--warn)}
.banner .dot{font-size:26px;line-height:1}.banner b{font-size:17px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.stat .n{font-size:26px;font-weight:650}.stat .l{color:var(--mute);font-size:13px}.stat.bad .n{color:var(--warn)}.stat.good .n{color:var(--ok)}
.item{background:var(--card);border:1px solid var(--line);border-left:6px solid var(--ok);border-radius:12px;padding:16px;margin:14px 0;display:grid;grid-template-columns:auto 1fr;gap:18px}
.item.bad{border-left-color:var(--warn)}
.pics{display:flex;gap:10px;align-items:flex-start;flex-wrap:wrap}
.pic{margin:0;text-align:center}.pic figcaption{font-size:11.5px;color:var(--mute);margin-top:4px}
.frame{position:relative;display:inline-block;line-height:0}.pic img{max-width:210px;max-height:260px;border-radius:8px;border:1px solid var(--line)}
.box{position:absolute;border:3px solid #ff2d2d;box-shadow:0 0 0 1px #fff;border-radius:3px}
.arrow{align-self:center;color:var(--mute);font-size:22px}
.nopic{width:150px;height:110px;border:1px dashed var(--line);border-radius:8px;color:var(--mute);font-size:12px;display:flex;align-items:center;justify-content:center;text-align:center;padding:6px}
.head{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:6px}
.pill{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;background:var(--okbg);color:var(--ok)}.pill.bad{background:var(--warnbg);color:var(--warn)}
.tag{font-size:12px;color:var(--mute);border:1px solid var(--line);border-radius:6px;padding:1px 7px}
.fname{font-weight:600;font-size:16px}.meaning{margin:4px 0 8px}.reason{color:var(--mute);font-size:13.5px;margin:2px 0}
.meta{color:var(--mute);font-size:13px;margin-top:8px}.region{margin-top:6px;font-size:13.5px;color:var(--warn);font-weight:600}
details{margin-top:8px;font-size:13px}summary{cursor:pointer;color:var(--accent)}details table{margin-top:6px}
table{border-collapse:collapse;width:100%;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{padding:8px 12px;border-bottom:1px solid var(--line);text-align:left;font-size:13.5px;vertical-align:top}th{background:var(--code);color:var(--mute);font-weight:600}
.find{background:var(--warnbg);color:var(--warn);border-radius:10px;padding:10px 14px;margin:8px 0;font-size:14px}
.note{color:var(--mute);font-size:13px;margin-top:30px;border-top:1px solid var(--line);padding-top:14px}
@media (max-width:640px){.item{grid-template-columns:1fr}}
@media print{body{background:#fff;color:#000}.item,.stat,table{break-inside:avoid;box-shadow:none}details{display:block}details>summary{display:none}}
"""


def _thumb(path: Path, expect_hash: str, box=None) -> Optional[Dict[str, Any]]:
    """A small JPEG of a stored file as a data URI, or None if the file is missing, changed or not an image."""
    try:
        if not path.exists() or sha256_file(path) != expect_hash:
            return None
        with Image.open(path) as im:
            im.load()
            raw_size = im.size
            shown = ImageOps.exif_transpose(im)
            same_geometry = shown.size == raw_size            # the box is in stored-pixel coordinates
            rgb = shown.convert("RGB")
            rgb.thumbnail((THUMB, THUMB))
            buf = io.BytesIO()
            rgb.save(buf, "JPEG", quality=80)
        return {"uri": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), "w": raw_size[0], "h": raw_size[1], "ok": same_geometry}
    except Exception:  # noqa: BLE001 - a picture is a convenience, never a reason to fail the report
        return None


def _figure(t: Optional[Dict[str, Any]], caption: str, bbox=None) -> str:
    if t is None:
        return f"<figure class='pic'><div class='nopic'>no picture available</div><figcaption>{E(caption)}</figcaption></figure>"
    overlay = ""
    if bbox and t["ok"] and len(bbox) == 4:
        l, tp, rt, bt = bbox
        overlay = (f"<div class='box' style='left:{100 * l / t['w']:.2f}%;top:{100 * tp / t['h']:.2f}%;"
                   f"width:{100 * (rt - l) / t['w']:.2f}%;height:{100 * (bt - tp) / t['h']:.2f}%'></div>")
    return (f"<figure class='pic'><div class='frame'><img alt='{E(caption)}' src='{t['uri']}'>{overlay}</div>"
            f"<figcaption>{E(caption)}</figcaption></figure>")


def _meta_text(m: Dict[str, Any]) -> str:
    from .verifier import _meta_line

    return _meta_line(m)


def render(r, images: bool = True) -> str:
    bundle = Path(r.bundle) if (images and r.bundle) else None
    evidence = bundle / "evidence" if bundle else None
    by_item = {m["item"]: m for m in r.metadata}
    first_seq = {}
    for i in r.items:
        first_seq.setdefault(i.item, i.seq)

    bad = len(r.flags) + len(r.record_findings)
    if not r.integrity_ok:
        banner = ("bad", "&#9888;", "Log integrity FAILED", "Signatures, the hash chain or the signed head do not verify. Do not rely on this log.")
    elif bad:
        banner = ("bad", "&#9873;", f"{len(r.flags)} item(s) and {len(r.record_findings)} record check(s) need review",
                  "The log itself is intact, but some content or records do not match what was declared.")
    else:
        banner = ("ok", "&#10003;", "Log intact and all items consistent", "Every signature and hash verifies, and every item matches what the log says about it.")

    cards = []
    for i in r.items:
        name = r.names.get(i.seq, "")
        parent = r.parents.get(i.seq)
        bbox = i.details.get("unexplained_bbox") if i.flagged else None      # the detector reports its best region even for a passing item
        figs = ""
        if evidence is not None:
            if parent:
                figs += _figure(_thumb(evidence / parent, parent), f"parent{' #' + str(first_seq[parent]) if parent in first_seq else ''}") + "<div class='arrow'>&rarr;</div>"
            figs += _figure(_thumb(evidence / i.item, i.item), "this file" if not bbox else "this file (red box: unexplained)", bbox)
        reasons = "".join(f"<div class='reason'>{E(x)}</div>" for x in i.reasons)
        region = f"<div class='region'>Unexplained region (left, top, right, bottom): {E(str(bbox))} pixels</div>" if bbox else ""
        tech = {k: v for k, v in i.details.items() if k != "unexplained_bbox" and v is not None}
        detail = ("<details><summary>Technical numbers</summary><table>" + "".join(
            f"<tr><th>{E(str(k))}</th><td>{E(str(v))}</td></tr>" for k, v in tech.items()) + "</table></details>") if tech else ""
        meta = f"<div class='meta'>{E(_meta_text(by_item[i.item]))}</div>" if i.item in by_item else ""
        notes = "".join(f"<div class='meta'>Note: {E(n)}</div>" for n in (by_item.get(i.item, {}).get("notes") or []))
        cards.append(
            f"<div class='item{' bad' if i.flagged else ''}'><div class='pics'>{figs}</div><div>"
            f"<div class='head'><span class='tag'>#{i.seq}</span><span class='tag'>{E(i.entry_type)}</span>"
            f"<span class='pill{' bad' if i.flagged else ''}'>{E(i.verdict)}</span></div>"
            f"<div class='fname'>{E(name) if name else '(file name not recorded)'}</div>"
            f"<div class='sub'>hash <code>{E(i.item[:16])}…</code></div>"
            f"<p class='meaning'>{E(MEANING.get(i.verdict, ''))}</p>{reasons}{region}{meta}{notes}{detail}</div></div>")

    integ = "".join(f"<div class='find'>{E(f.code)}: {E(f.message)}</div>" for f in r.integrity_findings)
    rec = "".join(f"<div class='find'>{E(f.code)}"
                  f"{' at entry ' + str(f.seq) if f.seq is not None else ''}: {E(f.message)}</div>" for f in r.record_findings)

    cases = ""
    for cid, c in r.cases.items():
        state = f"closed at entry {c['closed']}" if c["closed"] is not None else "open"
        rows = "".join(
            f"<tr><td><code>{E(m['item'][:12])}</code></td><td>{E(str(m['role']))}</td><td>entry {m['added']}</td>"
            f"<td>{E(m['parent'][:12]) + ('' if m['parent_in_case'] else ' (parent NOT in this case)') if m['parent'] else ''}</td></tr>"
            for m in c["members"])
        cases += (f"<h2>Case {E(cid)}: {E(c['title'] or '(no title)')}</h2><p class='sub'>{len(c['members'])} items, {state}, "
                  f"manifest <code>{E(c['manifest'][:16])}…</code></p>"
                  f"<table><tr><th>Item</th><th>Role</th><th>Added</th><th>Derived from</th></tr>{rows}</table>")

    def stat(n, label, cls=""):
        return f"<div class='stat {cls}'><div class='n'>{n}</div><div class='l'>{E(label)}</div></div>"

    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Evidence provenance report: {E(r.station)}</title><style>{CSS}</style></head><body><div class='wrap'>"
        f"<h1>Evidence provenance report</h1><div class='sub'>Station <b>{E(r.station)}</b> &middot; key <code>{E(r.key_id)}</code> "
        f"&middot; signed head size {E(str(r.head.get('size')))}, root <code>{E(str(r.head.get('root'))[:16])}…</code></div>"
        f"<div class='banner {banner[0]}'><div class='dot'>{banner[1]}</div><div><b>{E(banner[2])}</b><div class='sub'>{E(banner[3])}</div></div></div>"
        f"<div class='stats'>{stat(r.entries, 'log entries')}{stat(len(r.items), 'items checked')}"
        f"{stat(len(r.flags), 'items flagged', 'bad' if r.flags else 'good')}"
        f"{stat('OK' if r.integrity_ok else 'FAILED', 'log integrity', 'good' if r.integrity_ok else 'bad')}"
        f"{stat(len(r.cases), 'cases')}</div>{integ}"
        f"<h2>Items</h2>{''.join(cards) or '<p class=sub>No items in this log.</p>'}"
        f"{('<h2>Record checks</h2>' + rec) if rec else ''}{cases}"
        "<div class='note'><b>How to read this.</b> Items are identified by their SHA-256 hash. A file name is only what the file was "
        "called when it was logged, and anyone can rename a file. Camera details come from the file's own EXIF data, which "
        "can be edited, so they show what the file said and not that it is true. A flagged item means the file does not match what the "
        "log declared about it; it does not by itself prove who changed it or why. Pictures are shrunk copies of the stored files.</div>"
        "</div></body></html>"
    )
