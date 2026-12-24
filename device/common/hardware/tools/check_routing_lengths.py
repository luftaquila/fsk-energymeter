"""Check routing skew between pad centres using KiCad 10's Python bindings.

Shortest routed centreline plus board thickness per through via; pours and stubs are ignored.
Exit codes: 0 pass, 1 skew limit exceeded, 2 input or measurement error.
"""

import argparse
import hashlib
import heapq
import itertools
import json
import math
import sys
from collections import defaultdict
from functools import cache
from pathlib import Path

# (group, limit mm, reference, signals); each signal is compared with the reference.
MAIN = (
    (
        "SD",
        0.50,
        ("/SD_CLK", "U4.19", "J3.5"),
        (
            ("/SD_CMD", "U4.20", "J3.3"),
            ("/SD_D0", "U4.15", "J3.7"),
            ("/SD_D1", "U4.16", "J3.8"),
            ("/SD_D2", "U4.17", "J3.1"),
            ("/SD_D3", "U4.18", "J3.2"),
        ),
    ),
    (
        "Shunt ADC, post-filter",
        2.00,
        ("Net-(U2-AIN2P)", "R10.2", "U2.7"),
        (("Net-(U2-AIN2N)", "R11.2", "U2.8"),),
    ),
    (
        "ADC SPI, MCU side",
        5.00,
        ("/ADC_SCLK", "U4.31", "U3.3"),
        (
            ("/ADC_MOSI", "U4.30", "U3.4"),
            ("/ADC_MISO", "U4.29", "U3.5"),
        ),
    ),
    (
        "ADC SPI, isolated side",
        5.00,
        ("Net-(U2-SCLK)", "U3.14", "U2.14"),
        (
            ("Net-(U2-DIN)", "U3.13", "U2.16"),
            ("Net-(U2-DOUT)", "U3.12", "U2.15"),
        ),
    ),
    ("CAN bus", 1.00, ("/CAN_H", "U5.7", "J1.3"), (("/CAN_L", "U5.6", "J1.4"),)),
    # D- reaches A7 through B7, so the A side is longer. Its limit allows for that branch.
    ("USB HS A", 1.50, ("/USB_HS_DP", "U4.55", "J4.A6"), (("/USB_HS_DM", "U4.54", "J4.A7"),)),
    ("USB HS B", 1.27, ("/USB_HS_DP", "U4.55", "J4.B6"), (("/USB_HS_DM", "U4.54", "J4.B7"),)),
    ("USB FS", 1.27, ("/USB_FS_DP", "U4.14", "J5.6"), (("/USB_FS_DM", "U4.13", "J5.1"),)),
)
WIRELESS = (
    ("CAN bus", 1.00, ("/CAN_H", "U3.7", "J6.4"), (("/CAN_L", "U3.6", "J6.5"),)),
    ("USB FS", 1.27, ("/USB_FS_DP", "U2.33", "J4.6"), (("/USB_FS_DM", "U2.32", "J4.1"),)),
)
CONTROLLER = (
    # As on the main board, D- reaches A7 through B7.
    ("USB A", 1.50, ("/USB_DP", "U3.33", "J1.A6"), (("/USB_DM", "U3.32", "J1.A7"),)),
    ("USB B", 1.27, ("/USB_DP", "U3.33", "J1.B6"), (("/USB_DM", "U3.32", "J1.B7"),)),
)
GROUPS = {
    "fsk-energymeter-main": MAIN,
    "fsk-energymeter-wireless": WIRELESS,
    "fsk-energymeter-controller": CONTROLLER,
}


def xy(point):
    return point.x, point.y


def millimetres(a, b):
    return math.dist(a[:2], b[:2]) / 1_000_000


class RoutedNet:
    def __init__(self, board, name):
        import pcbnew

        self.edges = defaultdict(list)
        self.name = name
        nodes = defaultdict(set)
        segments = []
        for item in board.GetTracks():
            if item.GetNetname() != name:
                continue
            if isinstance(item, pcbnew.PCB_VIA):
                if item.TopLayer() != pcbnew.F_Cu or item.BottomLayer() != pcbnew.B_Cu:
                    raise ValueError(f"{name} contains a non-through via with an unsupported span")
                a, b = (xy(item.GetPosition()) + (layer,) for layer in (pcbnew.F_Cu, pcbnew.B_Cu))
                nodes[a[2]].add(a)
                nodes[b[2]].add(b)
                self.connect(a, b, board.GetDesignSettings().GetBoardThickness() / 1_000_000)
            elif item.GetClass() == "PCB_TRACK":
                layer = item.GetLayer()
                a, b = (xy(point) + (layer,) for point in (item.GetStart(), item.GetEnd()))
                nodes[layer].update((a, b))
                segments.append((a, b))
            else:
                raise ValueError(f"{name} contains unsupported copper {item.GetClass()}")

        for a, b in segments:
            dx, dy = b[0] - a[0], b[1] - a[1]
            squared = dx * dx + dy * dy
            if not squared:
                raise ValueError(f"Zero-length segment on {name}")
            # Split a physical T and a track crossing a via centre. KiCad coordinates are integer nm.
            stations = []
            for p in nodes[a[2]]:
                vx, vy = p[0] - a[0], p[1] - a[1]
                projection = vx * dx + vy * dy
                if 0 <= projection <= squared and abs(dx * vy - dy * vx) <= 2 * math.sqrt(squared):
                    stations.append((projection, p))
            stations.sort()
            for (_, p), (_, q) in zip(stations, stations[1:]):
                self.connect(p, q, millimetres(p, q))

        for fp in board.GetFootprints():
            for pad in fp.Pads():
                if pad.GetNetname() != name:
                    continue
                label = f"{fp.GetReference()}.{pad.GetNumber()}"
                centre = xy(pad.GetPosition())
                for layer, points in nodes.items():
                    if not pad.IsOnLayer(layer):
                        continue
                    for p in points:
                        if pad.HitTest(pcbnew.VECTOR2I(*p[:2])):
                            self.connect(label, p, millimetres(centre, p))

    def connect(self, a, b, length):
        self.edges[a].append((b, length))
        self.edges[b].append((a, length))

    def length(self, start, end):
        for pad in (start, end):
            if pad not in self.edges:
                raise ValueError(f"{pad} has no track endpoint on {self.name}")
        best = {start: 0.0}
        sequence = itertools.count()
        pending = [(0.0, next(sequence), start)]
        while pending:
            total, _, node = heapq.heappop(pending)
            if total != best[node]:
                continue
            if node == end:
                return total
            for neighbour, length in self.edges[node]:
                new = total + length
                if new < best.get(neighbour, math.inf):
                    best[neighbour] = new
                    heapq.heappush(pending, (new, next(sequence), neighbour))
        raise ValueError(f"No routed path on {self.name} from {start} to {end}")


def inspect(board, groups):
    @cache
    def net(name):
        return RoutedNet(board, name)

    def route(name, start, end):
        return {"net": name, "from": start, "to": end, "mm": net(name).length(start, end)}

    rows = []
    for group, limit, timing, signals in groups:
        reference = route(*timing)
        for pads in signals:
            signal = route(*pads)
            difference = abs(reference["mm"] - signal["mm"])
            rows.append(
                {
                    "group": group,
                    "reference": reference,
                    "signal": signal,
                    "mismatch_mm": difference,
                    "limit_mm": limit,
                    "passed": difference <= limit + 1e-9,
                }
            )
    return rows


def check(path):
    try:
        import pcbnew
        import wx
    except ImportError as error:
        raise RuntimeError("Run with KiCad 10's Python (pcbnew and wx required)") from error

    if path.stem not in GROUPS:
        raise ValueError(f"No length groups for {path.name}")
    # Keep the console app alive while KiCad resolves configuration paths.
    wx.Log.SetLogLevel(wx.LOG_Warning)
    _app = wx.GetApp() or wx.AppConsole()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    board = pcbnew.LoadBoard(str(path.resolve()))
    if not board:
        raise ValueError(f"Cannot load {path}")
    rows = inspect(board, GROUPS[path.stem])
    return {
        "board_sha256": digest,
        "through_via_mm": board.GetDesignSettings().GetBoardThickness() / 1_000_000,
        "comparison_count": len(rows),
        "passed": all(row["passed"] for row in rows),
        "checks": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path, help="board to check: " + ", ".join(f"{k}.kicad_pcb" for k in GROUPS))
    parser.add_argument("--json", type=Path, metavar="FILE", help="write detailed measurements")
    args = parser.parse_args()
    try:
        if args.json and args.json.resolve() == args.board.resolve():
            parser.error("the report would overwrite the PCB")
        result = check(args.board)
        if args.json:
            args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))

    for row in result["checks"]:
        status = "PASS" if row["passed"] else "FAIL"
        print(
            f"{status} {row['group']:23} {row['signal']['net']:19} "
            f"{row['mismatch_mm']:.4f} / {row['limit_mm']:.2f} mm"
        )
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
