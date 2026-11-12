#!/usr/bin/env python3
"""Generate a synthetic demo experiment for Run Navigator.

Writes light SVG figures that look like the standard per-run figures of a solution-scattering
pump-probe experiment (total scattering, detector image, angular profile, jet stability, difference
signals with SVD, delay sampling), a runNNN.json per run, a few stacks and overview figures, and a
manifest.json so the folder can be served from any static web server (e.g. GitHub Pages).

All data are simulated. Nothing here is real beamtime data.

Usage
    python tools/make_demo.py                      # writes demo/xcs_demo/ with 150 runs
    python tools/make_demo.py --runs 500 --out demo/big
"""
import argparse
import base64
import json
import math
import os
import random
import shutil
import struct
import sys
import zlib

W, H = 360, 270                       # figure size (px); the viewer scales them
L, R, T, B = 52, 14, 46, 38           # plot margins
PW, PH = W - L - R, H - T - B

# ---------------------------------------------------------------- SVG helpers
def esc(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def svg(body, run, title):
    head = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
            f'font-family="Helvetica,Arial,sans-serif" font-size="10">'
            f'<rect width="{W}" height="{H}" fill="#fff"/>'
            f'<text x="{W / 2}" y="16" text-anchor="middle" font-size="12" font-weight="bold">{esc(run)}</text>'
            f'<text x="{W / 2}" y="31" text-anchor="middle" font-size="11">{esc(title)}</text>')
    return head + body + '</svg>'


def frame(xlabel, ylabel, xt=(), yt=()):
    """Axes box with tick labels. xt/yt: lists of (fraction 0..1, label)."""
    s = f'<rect x="{L}" y="{T}" width="{PW}" height="{PH}" fill="none" stroke="#333" stroke-width="0.8"/>'
    for f, lab in xt:
        x = L + f * PW
        s += f'<line x1="{x:.1f}" y1="{T + PH}" x2="{x:.1f}" y2="{T + PH + 3}" stroke="#333"/>' \
             f'<text x="{x:.1f}" y="{T + PH + 13}" text-anchor="middle">{esc(lab)}</text>'
    for f, lab in yt:
        y = T + PH - f * PH
        s += f'<line x1="{L - 3}" y1="{y:.1f}" x2="{L}" y2="{y:.1f}" stroke="#333"/>' \
             f'<text x="{L - 5}" y="{y + 3:.1f}" text-anchor="end">{esc(lab)}</text>'
    s += f'<text x="{L + PW / 2}" y="{H - 6}" text-anchor="middle">{esc(xlabel)}</text>'
    s += f'<text transform="translate(12 {T + PH / 2}) rotate(-90)" text-anchor="middle">{esc(ylabel)}</text>'
    return s


def ticks(lo, hi, n=5, fmt='{:g}'):
    return [(i / (n - 1), fmt.format(round(lo + (hi - lo) * i / (n - 1), 3))) for i in range(n)]


def polyline(xs, ys, x0, x1, y0, y1, color='#1f77b4', width=1.4, opacity=1.0):
    pts = ' '.join(f'{L + (x - x0) / (x1 - x0) * PW:.1f},{T + PH - (y - y0) / (y1 - y0) * PH:.1f}' for x, y in zip(xs, ys))
    return f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{width}" stroke-opacity="{opacity}"/>'


def cmap_div(v):                       # -1..1 -> blue-white-red
    v = max(-1.0, min(1.0, v))
    if v < 0:
        a = -v; return '#%02x%02x%02x' % (int(255 - 200 * a), int(255 - 170 * a), 255 - int(60 * a))
    return '#%02x%02x%02x' % (255 - int(40 * v), int(255 - 200 * v), int(255 - 210 * v))


def cmap_seq(v):                       # 0..1 -> dark blue to yellow (viridis-like)
    stops = [(0, (68, 1, 84)), (0.33, (59, 82, 139)), (0.66, (33, 145, 140)), (0.85, (94, 201, 98)), (1, (253, 231, 37))]
    v = max(0.0, min(1.0, v))
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if v <= b:
            t = (v - a) / (b - a)
            return '#%02x%02x%02x' % tuple(int(ca[i] + t * (cb[i] - ca[i])) for i in range(3))
    return '#fde725'


def png_uri(rgb_rows):
    """Tiny PNG (as a data: URI) from rows of (r, g, b) tuples, top row first; keeps heatmaps light."""
    h, w = len(rgb_rows), len(rgb_rows[0])
    raw = b''.join(b'\x00' + bytes(c for px in row for c in px) for row in rgb_rows)
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b'')
    return 'data:image/png;base64,' + base64.b64encode(png).decode()


def heatmap(z, cmap, lo, hi):
    """z: rows (bottom to top) of columns, drawn as a small embedded image stretched over the plot area."""
    norm = (lambda v: (v - lo) / (hi - lo)) if cmap is cmap_seq else (lambda v: v / hi)
    rows = [[tuple(int(cmap(norm(v))[k:k + 2], 16) for k in (1, 3, 5)) for v in row] for row in reversed(z)]
    return f'<image x="{L}" y="{T}" width="{PW}" height="{PH}" preserveAspectRatio="none" href="{png_uri(rows)}"/>'


# ---------------------------------------------------------------- physics-ish models
Q = [0.5 + 3.5 * i / 59 for i in range(60)]                      # 0.5 .. 4 1/A


def s_of_q(q, temp):
    """Water-like total scattering: main peak near 2 1/A shifting with temperature."""
    p = 2.0 - 0.003 * (temp - 20)
    return 1.0 + 1.6 * math.exp(-((q - p) / 0.55) ** 2) + 0.5 * math.exp(-((q - 3.0) / 0.5) ** 2) + 0.4 * math.exp(-q)


def dshape(q):
    """Difference signal shape: heating (derivative of the main peak) plus a small solute term."""
    return -(q - 2.0) / 0.55 * math.exp(-((q - 2.0) / 0.55) ** 2) + 0.25 * math.sin(3.2 * q) * math.exp(-0.3 * q)


def kinetics(t, t0=0.0, sig=0.08, tau=1.5):
    step = 0.5 * (1 + math.erf((t - t0) / (sig * math.sqrt(2))))
    return step * (0.55 + 0.45 * math.exp(-max(t - t0, 0) / tau))


# ---------------------------------------------------------------- figures
def fig_total_1d(run, temp, rnd):
    ys = [s_of_q(q, temp) * (1 + rnd.gauss(0, 0.004)) for q in Q]
    return svg(frame('Q (1/Å)', 'S(Q) (arb.)', ticks(0.5, 4, 8), ticks(0, 3, 4)) + polyline(Q, ys, 0.5, 4, 0, 3), run, 'Total scattering curve')


def fig_total_2d(run, temp, rnd):
    n, cx, cy = 64, 32 + rnd.uniform(-1.5, 1.5), 30 + rnd.uniform(-1.5, 1.5)
    z = []
    for j in range(n):
        row = []
        for i in range(n):
            r = math.hypot(i - cx, j - cy); q = 0.5 + 3.5 * r / 40
            v = 0.0 if r < 3 or (abs(i - cx) < 1.2 and j > cy) else s_of_q(q, temp) * (1 + rnd.gauss(0, 0.03)) * (1 if r < 44 else 0.2)
            row.append(v)
        z.append(row)
    body = heatmap(z, cmap_seq, 0, 3.0)
    return svg(body + frame('x (pixel)', 'y (pixel)', ticks(0, 1920, 4, '{:.0f}'), ticks(0, 1920, 4, '{:.0f}')), run, 'Average scattering image on detector')


def fig_angular(run, temp, rnd):
    aniso = rnd.uniform(0.0, 0.15)
    z = [[s_of_q(q, temp) * (1 + aniso * math.cos(2 * math.radians(phi))) for q in Q[::2]] for phi in range(0, 360, 20)]
    return svg(heatmap(z, cmap_seq, 0.8, 3.0) + frame('Q (1/Å)', 'φ (deg)', ticks(0.5, 4, 8), ticks(0, 360, 5, '{:.0f}')), run, 'Angular scattering profile')


def fig_jet(run, rnd, stable=True):
    pts = []
    for _ in range(140):
        i0 = rnd.uniform(0.1, 1.0)
        isc = i0 * (1 + rnd.gauss(0, 0.03 if stable else 0.12)) * (1 if stable or rnd.random() > 0.2 else rnd.uniform(0.2, 0.7))
        pts.append((i0, isc))
    s = ''.join(f'<circle cx="{L + x / 1.1 * PW:.1f}" cy="{T + PH - y / 1.2 * PH:.1f}" r="2.6" fill="{cmap_seq(0.25 + 0.7 * rnd.random())}" fill-opacity="0.75"/>' for x, y in pts)
    return svg(s + frame('IPM5 (arb.)', 'I scat (arb.)', ticks(0, 1.1, 6), ticks(0, 1.2, 4)), run, 'Jet stability')


def diff_maps(scan, rnd):
    """Returns (x axis values, xlabel, amplitude(x)) for a pump-probe scan."""
    if scan == 'lxt_fast':
        xs = [-0.5 + 2.5 * i / 39 for i in range(40)]; return xs, 'delay (ps)', [kinetics(x) for x in xs]
    if scan == 'lxt':
        xs = [-1, -0.5, -0.2, 0, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100]
        return list(range(len(xs))), 'delay bin (log-spaced)', [kinetics(x, tau=30) for x in xs]
    if scan in ('lens_h', 'lens_v'):
        c, w = rnd.uniform(-0.05, 0.05), rnd.uniform(0.08, 0.14)
        xs = [-0.3 + 0.6 * i / 30 for i in range(31)]; return xs, f'{scan} (mm)', [math.exp(-((x - c) / (w / 2.355)) ** 2 / 2) for x in xs]
    xs = [0.2 + 3.8 * i / 20 for i in range(21)]                     # lxe power titration
    return xs, 'lxe (uJ)', [x / (1 + 0.25 * x) for x in xs]


def fig_diff_2d(run, scan, rnd):
    xs, xl, amp = diff_maps(scan, rnd)
    qs = Q[::2]
    z = [[a * dshape(q) + rnd.gauss(0, 0.03) for a in amp] for q in qs]
    title = {'lxt_fast': 'Fast delay scan', 'lxt': 'Rough timing', 'lxe': 'Power-titration'}.get(scan, 'Overlap')
    nt = 6 if scan == 'lxt_fast' else 5
    return svg(heatmap(z, cmap_div, -0.5, 0.5) + frame(xl, 'Q (1/Å)', ticks(min(xs), max(xs), nt, '{:.2g}'), ticks(0.5, 4, 8)), run, title)


def fig_diff_1d(run, scan, rnd):
    xs, xl, amp = diff_maps(scan, rnd)
    a1 = [a * (1 + rnd.gauss(0, 0.03)) for a in amp]
    a2 = [0.18 * abs(math.sin(2 * i / len(xs) * math.pi)) * max(amp) + abs(rnd.gauss(0, 0.02)) for i in range(len(xs))]
    a3 = [abs(rnd.gauss(0, 0.03)) for _ in xs]
    x0, x1 = min(xs), max(xs)
    body = frame(xl, '|V·S·mean(U)|', ticks(x0, x1, 6 if scan == 'lxt_fast' else 5, '{:.2g}'), ticks(0, 1.2, 4))
    body += polyline(xs, a3, x0, x1, 0, 1.2, '#2ca02c', 1.2, 0.5) + polyline(xs, a2, x0, x1, 0, 1.2, '#ff7f0e', 1.2, 0.5) + polyline(xs, a1, x0, x1, 0, 1.2, '#1f77b4', 1.8)
    title = 'SVD'
    if scan in ('lens_h', 'lens_v'):
        c = xs[max(range(len(a1)), key=a1.__getitem__)]
        fw = (sum(1 for a in a1 if a > 0.5 * max(a1)) * (x1 - x0) / (len(xs) - 1))
        fit = [max(a1) * math.exp(-((x - c) / (fw / 2.355)) ** 2 / 2) for x in xs]
        body += polyline(xs, fit, x0, x1, 0, 1.2, '#d62728', 1.2) + f'<text x="{L + 8}" y="{T + 14}" fill="#d62728">center: {c:.3f} mm  FWHM: {fw:.3f} mm</text>'
        title = 'SVD and Fit'
    body += f'<text x="{L + PW - 6}" y="{T + 14}" text-anchor="end" fill="#1f77b4">SV1</text><text x="{L + PW - 6}" y="{T + 26}" text-anchor="end" fill="#ff7f0e">SV2</text><text x="{L + PW - 6}" y="{T + 38}" text-anchor="end" fill="#2ca02c">SV3</text>'
    return svg(body, run, title)


def fig_delay_sampling(run, rnd):
    centre, width = 0.75, 0.9
    xs = [-0.5 + 2.5 * i / 79 for i in range(80)]
    kde = [math.exp(-((x - centre) / width) ** 6) + 0.05 * rnd.random() for x in xs]
    body = frame('enc/las_delay + lxt (ps)', 'events (norm.)', ticks(-0.5, 2, 6), ticks(0, 1.2, 4))
    nb = 20
    for i in range(nb):
        x = -0.5 + 2.5 * (i + 0.5) / nb
        h = math.exp(-((x - centre) / width) ** 6) * rnd.uniform(0.75, 0.95)
        bx = L + i / nb * PW; bh = h / 1.2 * PH
        body += f'<rect x="{bx + 1:.1f}" y="{T + PH - bh:.1f}" width="{PW / nb - 2:.1f}" height="{bh:.1f}" fill="#9ecae1"/>'
    body += polyline(xs, kde, -0.5, 2, 0, 1.2, '#08519c', 1.6)
    return svg(body, run, 'Delay sampling')


# ---------------------------------------------------------------- experiment plan
def plan(n_runs, rnd):
    """Sequence of runs like a real beamtime: darks, statics, overlap and timing, then delay scans and titrations."""
    seq = []
    def add(k, scan, temp, sample):
        for _ in range(k): seq.append((scan, temp, sample))
    add(2, 'dark', 20, 'none'); add(3, 'static', 20, 'water')
    add(2, 'lens_h', 20, 'water'); add(2, 'lens_v', 20, 'water'); add(3, 'lxt', 20, 'water')
    while len(seq) < n_runs:
        temp = rnd.choice([5, 10, 15, 20, 25])
        sample = rnd.choice(['water', 'sample A', 'sample A', 'sample B'])
        add(1, 'static', temp, sample)
        add(rnd.randint(6, 12), 'lxt_fast', temp, sample)
        if rnd.random() < 0.35: add(rnd.randint(2, 3), 'lxe', temp, sample)
        if rnd.random() < 0.25: add(1, rnd.choice(['lens_h', 'lens_v']), temp, sample)
        if rnd.random() < 0.2: add(1, 'dark', temp, 'none')
    return seq[:n_runs]


FIGS = {  # figure number -> name, used for scans
    1: 'Total_Scat_1D', 2: 'Total_Scat_2D', 3: 'Angular_Scat', 4: 'Jet_stability',
    5: 'Diff_2D', 6: 'Diff_1D', 7: 'Delay_Sampling'}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def make(out, n_runs, seed):
    rnd = random.Random(seed)
    if os.path.isdir(out):
        shutil.rmtree(out)
    figdir = os.path.join(out, 'figures')
    runs = plan(n_runs, rnd)
    by_scan = {}
    for i, (scan, temp, sample) in enumerate(runs, start=1):
        rn = f'run{i:03d}'
        label = f'run {i}'
        figs = {1: fig_total_1d(label, temp, rnd), 2: fig_total_2d(label, temp, rnd), 4: fig_jet(label, rnd, rnd.random() > 0.08)}
        if scan != 'dark':
            figs[3] = fig_angular(label, temp, rnd)
        if scan in ('lxt_fast', 'lxt', 'lens_h', 'lens_v', 'lxe'):
            figs[5] = fig_diff_2d(label, scan, rnd)
            figs[6] = fig_diff_1d(label, scan, rnd)
        if scan == 'lxt_fast':
            figs[7] = fig_delay_sampling(label, rnd)
        for k, text in figs.items():
            write(os.path.join(figdir, f'{rn}_{k:02d}_{FIGS[k]}.svg'), text)
        n_evt = rnd.choice([12, 18, 24, 35, 36, 48, 60]) if scan != 'dark' else 6
        info = {'Scan': scan, 'Temp': f'{temp}C', 'n_evt': f'{n_evt}k', 'Sample': sample}
        write(os.path.join(figdir, f'{rn}.json'), json.dumps(info, indent=1) + '\n')
        by_scan.setdefault((scan, temp, sample), []).append(rn)

    # stacks: the three largest groups of fast delay scans, one power titration, one overlap pair
    fast = sorted(((k, v) for k, v in by_scan.items() if k[0] == 'lxt_fast'), key=lambda kv: -len(kv[1]))[:3]
    stacks = [(f'{s} {t}C delay scan', v, 'all good shots; jet stable', 'rebin in 50 fs steps from -0.5 to 2 ps; SVD; fit 1 exponential') for (_, t, s), v in fast]
    lxe = [(k, v) for k, v in by_scan.items() if k[0] == 'lxe']
    if lxe:
        (_, t, s), v = max(lxe, key=lambda kv: len(kv[1]))
        stacks.append((f'{s} {t}C power titration', v, 'check linear regime', 'SVD amplitude vs lxe; linear fit below 2 uJ'))
    stackdir = os.path.join(out, 'stacks')
    for n, (name, rns, comments, analysis) in enumerate(stacks, start=1):
        sid = f'stack{n:02d}'
        write(os.path.join(stackdir, f'{sid}.json'), json.dumps({
            'stack': sid, 'name': name, 'comments': comments, 'analysis': analysis,
            'runs': ', '.join(rns), 'n_runs': len(rns), 'folder': os.path.basename(out.rstrip('/'))}, indent=2) + '\n')
        if n <= 2:   # stacked figures for the first two stacks
            lab = f'{sid} ({len(rns)} runs)'
            write(os.path.join(stackdir, sid, '01_Diff_2D_stacked.svg'), fig_diff_2d(lab, 'lxt_fast', rnd))
            write(os.path.join(stackdir, sid, '02_SVD_stacked.svg'), fig_diff_1d(lab, 'lxt_fast', rnd))
            write(os.path.join(stackdir, sid, '03_Delay_Sampling_stacked.svg'), fig_delay_sampling(lab, rnd))
            write(os.path.join(stackdir, sid, 'fit.json'), json.dumps({'model': '1 exponential', 'tau_ps': round(rnd.uniform(1.2, 1.8), 2), 't0_ps': round(rnd.uniform(-0.03, 0.03), 3)}, indent=1) + '\n')
    write(os.path.join(stackdir, 'background', '01_dark_average.svg'), fig_total_1d('darks', 20, rnd))

    # overview: scan type and temperature along the experiment
    order = ['dark', 'static', 'lens_h', 'lens_v', 'lxt', 'lxe', 'lxt_fast']
    cols = {'dark': '#555', 'static': '#8c564b', 'lens_h': '#9467bd', 'lens_v': '#e377c2', 'lxt': '#ff7f0e', 'lxe': '#2ca02c', 'lxt_fast': '#1f77b4'}
    body = frame('run', '', ticks(1, n_runs, 5, '{:.0f}'))
    for j, sc in enumerate(order):
        y = T + PH - (j + 0.5) / len(order) * PH
        body += f'<text x="{L - 5}" y="{y + 3:.1f}" text-anchor="end">{sc}</text>'
    for i, (scan, _, _) in enumerate(runs):
        j = order.index(scan)
        body += f'<rect x="{L + i / n_runs * PW:.1f}" y="{T + PH - (j + 0.8) / len(order) * PH:.1f}" width="{max(PW / n_runs, 1.2):.1f}" height="{0.6 / len(order) * PH:.1f}" fill="{cols[scan]}"/>'
    write(os.path.join(out, 'overview', '01_scan_timeline.svg'), svg(body, 'overview', 'Scan type per run'))
    temps = [t for _, t, _ in runs]
    body = frame('run', 'T (°C)', ticks(1, n_runs, 5, '{:.0f}'), ticks(0, 30, 4, '{:.0f}')) + polyline(range(1, n_runs + 1), temps, 1, n_runs, 0, 30, '#d62728', 1.6)
    write(os.path.join(out, 'overview', '02_temperature.svg'), svg(body, 'overview', 'Sample temperature'))
    write(os.path.join(out, 'overview', 'detector', '01_gain_map.svg'), fig_angular('detector', 20, rnd))

    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
    from make_manifest import write_manifest
    return write_manifest(out, quiet=True), len(runs), len(stacks)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    here = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument('--out', default=os.path.join(here, '..', 'demo', 'xcs_demo'))
    ap.add_argument('--runs', type=int, default=150)
    ap.add_argument('--seed', type=int, default=1)
    a = ap.parse_args()
    n, r, st = make(os.path.normpath(a.out), a.runs, a.seed)
    print(f'{a.out}: {r} runs, {st} stacks, {n} files in manifest.json')
