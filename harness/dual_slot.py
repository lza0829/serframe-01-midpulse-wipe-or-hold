from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FIX = Path(__file__).resolve().parents[1] / "data" / "fixtures"

_BEAT_RE = re.compile(
    r"beat=(?P<beat>\d+)\s+cell=(?P<cell>[A-Za-z_][A-Za-z0-9_]*)\s+"
    r"level=(?P<level>[01])\s+edge=(?P<edge>fall|rise|none)"
)


def _read_lines(path: Path) -> list[str]:
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def _decode_edges(edges: list[dict]) -> list[str]:
    """把发沿线拍按帧（start 分格）回解成字节集合，低位先出、与收字文件同口径。"""
    frames: list[list[dict]] = []
    cur: list[dict] = []
    for e in edges:
        if e["cell"] == "start" and cur:
            frames.append(cur)
            cur = []
        cur.append(e)
    if cur:
        frames.append(cur)

    out: list[str] = []
    for frame in frames:
        bits: dict[int, int] = {}
        parity = None
        stop = None
        for e in frame:
            m = re.fullmatch(r"d([0-7])", e["cell"])
            if m:
                bits[int(m.group(1))] = e["level"]
            elif e["cell"] == "parity":
                parity = e["level"]
            elif e["cell"] == "stop":
                stop = e["level"]
        if len(bits) == 8 and stop == 1:
            value = sum(bits[i] << i for i in range(8))
            calc_par = f"{value:08b}".count("1") & 1
            if parity == calc_par:
                out.append(f"{value:02X}")
    return out


def _read_slot(name: str) -> dict:
    """单槽私有读取：收字成列(bytes.txt) + 发沿线拍(tx_edges.txt)。"""
    base = FIX / name
    byte_lines = [ln for ln in _read_lines(base / "bytes.txt") if re.fullmatch(r"[0-9a-fA-F]{2}", ln)]
    edges = []
    for ln in _read_lines(base / "tx_edges.txt"):
        m = _BEAT_RE.search(ln)
        if m:
            edges.append(
                {
                    "beat": int(m.group("beat")),
                    "cell": m.group("cell"),
                    "level": int(m.group("level")),
                    "edge": m.group("edge"),
                }
            )
    decoded = _decode_edges(edges)
    bytes_upper = [b.upper() for b in byte_lines]
    return {
        "name": name,
        "bytes": bytes_upper,
        "edges": edges,
        "edge_tokens": [f"{e['beat']}:{e['cell']}:{e['edge']}" for e in edges],
        "decoded": decoded,
        "consistent": decoded == bytes_upper and bool(bytes_upper) and bool(edges),
    }


def probe_parallel() -> dict:
    """双线程各读一侧的收字与发沿；两侧私有字节/沿拍必须彼此隔离且自洽。"""
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_read_slot, "slot_a_line")
        fb = pool.submit(_read_slot, "slot_b_line")
        a, b = fa.result(), fb.result()

    bytes_leaked = a["bytes"] == b["bytes"]
    edges_leaked = a["edge_tokens"] == b["edge_tokens"]
    ok = (
        bool(a["bytes"])
        and bool(b["bytes"])
        and not bytes_leaked
        and not edges_leaked
        and a["consistent"]
        and b["consistent"]
    )
    if ok:
        note = "两槽收字与发沿双线程私有读数分开，发沿可回解各自收字"
    elif bytes_leaked or edges_leaked:
        note = "两槽私有账目相同，疑邻线串改"
    else:
        note = "邻槽发沿与收字不能自洽，私有读数残缺"
    return {
        "a": a["bytes"],
        "b": b["bytes"],
        "edge_a": a["edge_tokens"],
        "edge_b": b["edge_tokens"],
        "edge_count_a": len(a["edges"]),
        "edge_count_b": len(b["edges"]),
        "consistent_a": a["consistent"],
        "consistent_b": b["consistent"],
        "ok": ok,
        "note": note,
        "slots": {"a": a, "b": b},
    }
