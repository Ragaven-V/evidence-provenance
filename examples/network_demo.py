"""Three separate processes exchanging evidence over real network sockets (localhost).

    python examples/network_demo.py

Station A and a witness each run `python -m evidence_provenance serve` as their own process. Station B (this
script) fetches A's bundle, verifies it, then A's records are rewritten by an insider with A's own key. The
rewrite passes every local check; the witness's earlier head exposes it. Afterwards the servers are stopped
and B still verifies the bundle it holds: verification needs no network.
"""
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evidence_provenance.demo_scenario import make_scene, resigned_rewrite_bundle
from evidence_provenance.station import Station

T = 1_800_000_000


def cli(*args):
    r = subprocess.run([sys.executable, "-m", "evidence_provenance", *args], cwd=ROOT, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def start(*args):
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "evidence_provenance", "serve", *args, "--port", str(port)],
                            cwd=ROOT, stdout=subprocess.PIPE, text=True)
    assert "serving on" in proc.stdout.readline()
    return proc, f"http://127.0.0.1:{port}"


def show(title, code, out, lines=3):
    print(f"  {title}: exit {code}")
    for line in out.splitlines()[:lines]:
        print(f"      {line}")


def main():
    tmp = Path(tempfile.mkdtemp())
    a = Station.init(tmp / "A", "Station A (police)")
    for i in range(4):
        make_scene(20 + i).save(tmp / f"p{i}.png")
        a.collect(tmp / f"p{i}.png", "Officer R", "phone camera", now=T + i)
    witness = Station.init(tmp / "W", "Witness (court registry)")
    procs = []
    try:
        pa, url_a = start("--station", str(tmp / "A"))
        pw, url_w = start("--witness-store", str(tmp / "Wstore"), "--witness-station", str(tmp / "W"))
        procs += [pa, pw]
        print(f"Station A serves its bundle at {url_a}; the witness listens at {url_w}\n")

        print("1. A sends its signed head to the witness")
        show("push-head", *cli("push-head", str(tmp / "A"), url_w, "--receipt", str(tmp / "receipt.json")))
        print("\n2. Station B (another machine in real life) copies A's bundle and verifies it")
        t = time.time()
        code, out = cli("fetch", url_a, str(tmp / "B_copy"))
        size = sum(p.stat().st_size for p in (tmp / "B_copy").rglob("*") if p.is_file())
        show(f"fetch ({size / 1024:.0f} kB in {time.time() - t:.2f} s)", code, out, 1)
        code, out = cli("verify", str(tmp / "B_copy"))
        show("verify", code, "\n".join(x for x in out.splitlines() if x.startswith(("LOG", "SUMMARY"))), 2)
        show("audit-remote against the witness", *cli("audit-remote", url_w, str(tmp / "B_copy")))

        print("\n3. A keeps working; its log grows, the witness is told nothing new, B audits again")
        make_scene(30).save(tmp / "p9.png"); a.collect(tmp / "p9.png", "Officer R", "phone camera", now=T + 10)
        shutil.rmtree(tmp / "B_copy2", ignore_errors=True)
        cli("fetch", url_a, str(tmp / "B_copy2"))
        show("audit-remote", *cli("audit-remote", url_w, str(tmp / "B_copy2")))

        print("\n4. An insider rewrites entry 1 and re-signs the whole log with A's real key")
        forged = resigned_rewrite_bundle(a, tmp / "forged", 1, "collector", "Officer X")
        code, out = cli("verify", str(forged))
        show("verify alone (every signature and hash chain is valid)", code, "\n".join(x for x in out.splitlines() if x.startswith(("LOG", "SUMMARY"))), 2)
        show("audit-remote (the witness holds A's earlier head)", *cli("audit-remote", url_w, str(forged), "--proof", str(tmp / "proof.json")), 4)
        show("anyone checks the fork proof with A's public key", *cli("check-proof", str(tmp / "proof.json"), str(tmp / "B_copy")))
    finally:
        for p in procs:
            p.terminate(); p.wait(timeout=10)
    print("\n5. Servers stopped. B verifies the copy it already holds (offline)")
    show("verify", *cli("verify", str(tmp / "B_copy")), 1)


if __name__ == "__main__":
    main()
