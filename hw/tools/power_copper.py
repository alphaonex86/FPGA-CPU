#!/usr/bin/env python3
"""Fab gate: the copper of the converters carries their load and their exposed pads reach the planes
(kicad-cli's DRC looks at neither).

Usage: python3 hw/tools/power_copper.py socket3|c2mu [board.kicad_pcb]
Load table: amps per span; the cut comes from FPGAcommon's sw_current.py (1 oz outer copper).
"""
import pathlib
import sys

import pcbnew

import autoroute  # noqa: F401  (puts FPGAcommon/hw on the path)
import sw_current

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUTER_CU = 0.035
CORE = 2.45        # A: the whole 2.65 W of plan/power_history.md's worst workload at 1.1 V
IO, AUX = 1.0, 0.4
THERMAL_VIAS = 4   # in each converter's exposed pad
V5 = (CORE * 1.1 + IO * 3.3 + AUX * 2.5) / 5 / 0.85
V12 = V5 * 5 / 12 / 0.9
BOARDS = {"socket3": "hw/socket3-cyclonev/socket3-cyclonev.kicad_pcb", "c2mu": "hw/slot1-c2mu/slot1-c2mu.kicad_pcb"}
# C2 Mu: 30 W at 12 V in all (plan/slot1_c2.md), 3 A at 5 V (gen_c2mu_s6.py); 1.8 V and the GTP rails: Vivado's
# report_power (rtl/build/c2mu/power.rpt: Vccaux + Vccadc 0.157 A, MGTAVcc 0.240 A, MGTAVtt 0.239 A) + 25 %; the
# transceivers' 3.3 V is a guess
MU_IN, MU_V5, MU_FPGA, MU_IO, MU_AUX, MU_MGT = 2.5, 3.0, 1.0, 0.5, 0.2, 0.3
MU_BUCK = 0.5      # A at 5 V into each of PS2-PS4
# net, amps, from part, to part or parts together (None: the net's plane)
SPANS = {"socket3": [
    ("/V12_IN", V12, "J3", "F1"), ("/V12", V12, "F1", "PS1"), ("/PS1_SW", V5, "PS1", "L1"), ("/V5", V5, "L1", None),
    ("/V5", CORE * 1.1 / 5 / 0.85, "L1", "PS2"), ("/V5", AUX * 2.5 / 5 / 0.85, "L1", "PS3"), ("/V5", IO * 3.3 / 5 / 0.85, "L1", "PS4"),
    ("/PS2_SW", CORE, "PS2", "L2"), ("/VCC_1V1", CORE, "L2", None), ("/PS3_SW", AUX, "PS3", "L3"), ("/VCC_AUX25", AUX, "L3", "U1"),
    ("/PS4_SW", IO, "PS4", "L4"), ("/V3V3", IO, "L4", None)],
    "c2mu": [
    ("/V12_IN", MU_IN, "J3", "F1"), ("/V12", MU_IN, "F1", "J4"), ("/V12", MU_V5 * 5 / 12 / 0.9, "F1", "PS1"),
    ("/PS1_SW", MU_V5, "PS1", "L1"), ("/V5", MU_V5, "L1", None),
    ("/V5", MU_BUCK, "L1", "PS2"), ("/V5", MU_BUCK, "L1", "PS3"), ("/V5", MU_BUCK, "L1", "PS4"), ("/V5", 0.5, "L1", "F2"), ("/USB_VBUS", 0.5, "F2", "J6"),
    ("/PS2_SW", MU_FPGA, "PS2", "L2"), ("/VCC_1V0", MU_FPGA, "L2", "U1"), ("/PS3_SW", MU_AUX + 2 * MU_MGT, "PS3", "L3"),
    ("/VCC_1V8", MU_AUX + 2 * MU_MGT, "L3", ("U1", "U13", "U14")), ("/VCC_1V8", 2 * MU_MGT, "L3", ("U13", "U14")),
    ("/VCC_1V8", MU_AUX, "L3", "U1"), ("/VCC_1V8", MU_MGT, "L3", "U13"), ("/VCC_1V8", MU_MGT, "L3", "U14"),
    ("/PS4_SW", MU_IO, "PS4", "L4"), ("/VCC_3V3", MU_IO, "L4", None), ("/VCC_MGT10", MU_MGT, "U13", "U1"), ("/VCC_MGT12", MU_MGT, "U14", "U1")]}


def run(socket, path=None):
    board = pcbnew.LoadBoard(str(path or ROOT / BOARDS[socket]))
    short = 0
    for net, need, begin, end in SPANS[socket]:
        ends = (end,) if isinstance(end, str) else end
        have = sw_current.capacity(board, net, OUTER_CU, lambda r: r == begin, end and (lambda r: r in ends))
        short += have < need
        print(f"{net:11} {begin} to {'+'.join(ends or ['plane']):5} needs {need:.2f} A, carries {have:.2f} A{'' if have >= need else '  <-- SHORT'}")
    vias = [t.GetStart() for t in board.GetTracks() if t.GetClass() == "PCB_VIA" and t.GetNetname() == "/GND"]
    for f in board.GetFootprints():
        if f.GetReference().startswith("PS"):
            pad = max((p for p in f.Pads() if p.GetNetname() == "/GND"), key=lambda p: p.GetSizeX() * p.GetSizeY())
            n = sum(pad.HitTest(v) for v in vias)
            short += n < THERMAL_VIAS
            print(f"{f.GetReference()} exposed pad: {n} thermal vias{'' if n >= THERMAL_VIAS else '  <-- SHORT'}")
    if short:
        sys.exit(f"FAIL: {short} power span(s) or exposed pad(s) short of copper")


if __name__ == "__main__":
    run(*sys.argv[1:3])
