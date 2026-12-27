#!/usr/bin/env python3
"""Compare junction derivative smoothness of fit-point and control-point spline spans."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import tempfile
from collections import defaultdict
from decimal import Decimal, localcontext
from pathlib import Path
from statistics import median

import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "support"))
import c2_spline_precision_analysis as reference

ROOT = HERE.parents[1]
MANIFEST = HERE / "support" / "c2-spline-search" / "Cargo.toml"
DEGREE = 9
PRECISION = 100
SPACING_BANDS = [
    ("near_uniform", "[1, 1.25) near uniform", 1.25),
    ("mild", "[1.25, 1.5)", 1.5),
    ("moderate", "[1.5, 2)", 2.0),
    ("strong", "[2, 4)", 4.0),
    ("very_strong", ">=4", math.inf),
]


def interval_ratio(sample: dict) -> float:
    parameters = [reference.D(value) for value in sample["parameters"]]
    h0 = parameters[1] - parameters[0]
    h1 = parameters[2] - parameters[1]
    return float(max(h0, h1) / min(h0, h1))


def spacing_band(ratio: float) -> str:
    for key, _label, upper in SPACING_BANDS:
        if ratio < upper:
            return key
    return SPACING_BANDS[-1][0]


def insert_once(degree: int, knots: list[Decimal], controls: list[Decimal], knot: Decimal) -> tuple[list[Decimal], list[Decimal]]:
    count = len(controls)
    span = None
    for index in range(degree, count):
        if knots[index] <= knot < knots[index + 1]:
            span = index
    if span is None:
        raise ArithmeticError("could not locate the interior knot for exact knot insertion")
    new_controls = []
    for index in range(count + 1):
        if index + degree <= span:
            new_controls.append(controls[index])
        elif index > span:
            new_controls.append(controls[index - 1])
        elif knots[index + degree] > knots[index]:
            alpha = (knot - knots[index]) / (knots[index + degree] - knots[index])
            new_controls.append(alpha * controls[index] + (1 - alpha) * controls[index - 1])
        else:
            new_controls.append(controls[index])
    new_knots = knots[: span + 1] + [knot] + knots[span + 1 :]
    return new_knots, new_controls


def extract_c0_chain(degree: int, knots: list[Decimal], controls: list[Decimal], internal: Decimal) -> list[Decimal]:
    current_knots = knots[:]
    current_controls = controls[:]
    while sum(value == internal for value in current_knots) < degree:
        current_knots, current_controls = insert_once(degree, current_knots, current_controls, internal)
    return current_controls


def bspline_controls_for_reference(sample: dict, spans: list[list[list[Decimal]]]) -> tuple[list[list[Decimal]], list[Decimal], Decimal]:
    parameters = [reference.D(value) for value in sample["parameters"]]
    d = int(sample["d"])
    multiplicity = DEGREE - d
    knots = [parameters[0]] * (DEGREE + 1) + [parameters[1]] * multiplicity + [parameters[2]] * (DEGREE + 1)
    control_count = 10 + multiplicity
    columns = []
    for basis_index in range(control_count):
        unit = [Decimal(int(index == basis_index)) for index in range(control_count)]
        column = extract_c0_chain(DEGREE, knots, unit, parameters[1])
        if len(column) != 19:
            raise ArithmeticError(f"Bezier extraction produced {len(column)} chain controls, expected 19")
        columns.append(column)

    target_chain = []
    for axis in range(2):
        target_chain.append([point[axis] for point in spans[0]] + [point[axis] for point in spans[1][1:]])
    matrix = [[columns[column][row] for column in range(control_count)] for row in range(19)]
    gram = [
        [sum((matrix[row][i] * matrix[row][j] for row in range(19)), Decimal(0)) for j in range(control_count)]
        for i in range(control_count)
    ]
    controls_by_axis = []
    residual = Decimal(0)
    for target in target_chain:
        rhs = [sum((matrix[row][column] * target[row] for row in range(19)), Decimal(0)) for column in range(control_count)]
        solved = reference.solve_linear(gram, rhs)
        reconstructed = [sum((matrix[row][column] * solved[column] for column in range(control_count)), Decimal(0)) for row in range(19)]
        residual = max(residual, *(abs(actual - expected) for actual, expected in zip(reconstructed, target)))
        controls_by_axis.append(solved)
    control_points = [[controls_by_axis[0][index], controls_by_axis[1][index]] for index in range(control_count)]
    return control_points, knots, residual


def reference_jump(spans: list[list[list[Decimal]]], intervals: list[Decimal], order: int) -> list[Decimal]:
    left = [reference.endpoint_derivative([point[axis] for point in spans[0]], order, True, intervals[0]) for axis in range(2)]
    right = [reference.endpoint_derivative([point[axis] for point in spans[1]], order, False, intervals[1]) for axis in range(2)]
    return [left[axis] - right[axis] for axis in range(2)]


def linf(vector: list[float | Decimal]) -> float:
    return max((abs(float(value)) for value in vector), default=0.0)


def make_points(fit_samples: list[dict], control_results: list[dict]) -> list[dict]:
    lookup = {(int(item["curve"]), int(item["candidate"])): item for item in control_results}
    rows = []
    for sample in fit_samples:
        key = (int(sample["curve"]), int(sample["candidate"]))
        control_result = lookup.get(key)
        if control_result is None:
            raise ArithmeticError(f"control conversion omitted spline candidate {key}")
        exact_spans = reference.exact_source_controls(sample)[0]
        parameters = [reference.D(value) for value in sample["parameters"]]
        intervals = [parameters[1] - parameters[0], parameters[2] - parameters[1]]
        ratio = interval_ratio(sample)
        band = spacing_band(ratio)
        control_orders = {int(item["order"]): item for item in control_result["orders"]}
        for order in range(DEGREE + 1):
            ideal = reference_jump(exact_spans, intervals, order)
            measured = control_orders[order]
            fit_jump = [reference.D(value) for value in measured["fit_jump"]]
            control_jump = [reference.D(value) for value in measured["control_jump"]]
            fit_error = [fit_jump[axis] - ideal[axis] for axis in range(2)]
            control_error = [control_jump[axis] - ideal[axis] for axis in range(2)]
            rows.append({
                "curve": key[0],
                "candidate": key[1],
                "d": int(sample["d"]),
                "interval_ratio": ratio,
                "spacing_band": band,
                "order": order,
                "fit_gap": linf(fit_jump),
                "control_gap": linf(control_jump),
                "reference_gap": linf(ideal),
                "fit_error": linf(fit_error),
                "control_error": linf(control_error),
                "control_better": linf(control_error) < linf(fit_error),
                "tie": linf(control_error) == linf(fit_error),
            })
    return rows


def render_html(
    rows: list[dict],
    options: argparse.Namespace,
    candidate_count: int,
    curve_count: int,
    refusals: int,
    failed_curves: int,
    initial_error_rejections: int,
    max_basis_residual: Decimal,
) -> str:
    compact: dict[tuple[int, int], dict] = {}
    for row in rows:
        key = (row["curve"], row["candidate"])
        packed = compact.get(key)
        if packed is None:
            packed = {
                "curve": row["curve"],
                "candidate": row["candidate"],
                "d": row["d"],
                "interval_ratio": row["interval_ratio"],
                "spacing_band": row["spacing_band"],
                "fit_gap": [0.0] * (DEGREE + 1),
                "control_gap": [0.0] * (DEGREE + 1),
                "fit_error": [0.0] * (DEGREE + 1),
                "control_error": [0.0] * (DEGREE + 1),
            }
            compact[key] = packed
        order = row["order"]
        for metric in ("fit_gap", "control_gap", "fit_error", "control_error"):
            packed[metric][order] = row[metric]
    payload = json.dumps(list(compact.values()), separators=(",", ":"))
    groups: dict[tuple[int, int], list[dict]] = defaultdict(list)
    for row in rows:
        groups[(row["d"], row["order"])].append(row)
    table = []
    for (d, order), group in sorted(groups.items()):
        wins = sum(row["control_better"] for row in group)
        ties = sum(row["tie"] for row in group)
        median_fit = median(row["fit_error"] for row in group)
        median_control = median(row["control_error"] for row in group)
        table.append(
            f"<tr><td>{d}</td><td>{order}</td><td>{median_fit:.6e}</td><td>{median_control:.6e}</td>"
            f"<td>{wins}/{len(group)} ({wins / max(1, len(group)):.1%})</td><td>{ties}</td></tr>"
        )
    template = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fit-point vs control-point spline smoothness</title>
<style>
body{font:15px system-ui,sans-serif;max-width:1220px;margin:24px auto;padding:0 18px;color:#20262e}h1{font-size:1.5rem}.meta{color:#4a5562;line-height:1.5}.note{background:#f2f5f8;padding:12px 14px;border-radius:5px;margin:10px 0}.methodology{background:#f2f5f8;padding:12px 18px;border-radius:5px;margin:12px 0}.methodology h2{margin:2px 0 8px;font-size:1.15rem}.methodology p{line-height:1.5;margin:8px 0}canvas{display:block;width:100%;height:620px;border:1px solid #d4d9df;background:white}label{margin-right:14px}select{font:inherit;padding:4px 8px}table{border-collapse:collapse;margin:12px 0}td,th{border:1px solid #d4d9df;padding:6px 9px;text-align:right}td:first-child,td:nth-child(2),th:first-child,th:nth-child(2){text-align:center}
</style></head><body>
<h1>Junction smoothness: fit-point vs control-point output</h1>
<section class="methodology"><h2>Methodology</h2>
<p>This report compares how smoothly adjacent Bezier spans meet when produced from fit-point splines and from control-point splines representing the same input-defined curves. We generated two-span, degree-9 curves and measured derivative jumps at their shared endpoint. There are 100 accepted starting curves for each continuity order from 4 through 8.</p>
<p><b>Sample population.</b> <code>d</code> denotes the requested continuity order at the join; every curve still has degree 9. <code>h0</code> and <code>h1</code> are the two parameter-interval lengths: if the knot parameters are <code>t0=0</code>, <code>t1</code>, and <code>t2</code>, then <code>h0=t1-t0</code> and <code>h1=t2-t1</code>. They are measured in parameter space, not in x/y coordinate units.</p>
<p><code>local_scale</code> is a geometric coordinate scale, measured here in millimeters because SolidCraft model coordinates are in mm. It sets how far apart the three fit points are and how large their derivative-handle offsets are: point-to-point offsets are on the order of <code>local_scale</code>, and an order-j handle offset is on the order of <code>local_scale/3^j</code>. It also sets part of the coordinate-search step size.</p>
<p><b>Shared sampling bounds.</b> Every d uses the same proposed ranges: <code>local_scale</code> is linear-uniform on [1,10] mm; <code>h0</code> and <code>h1</code> are each independently log-uniform on [0.1,10] parameter units. Since samples with large initial error are discarded, the retained samples can have different distributions after over-limit starts are rejected.</p>
<p>Log-uniform means the logarithm of the value is uniform, so multiplicative ranges are sampled evenly. The spacing ratio is <code>r=max(h0,h1)/min(h0,h1)</code>; <code>r=1</code> means equal intervals. Seed: __SEED__.</p>
<p><b>Initial acceptance and search.</b> The production fit-point fitter must return two spans. At their junction, the initial error is the maximum over derivative orders 1 through d of the L-infinity norm of the difference between the left-end and right-start derivatives (largest absolute x or y component). Coordinates are in mm; an order-k derivative is in mm per parameter-unit^k. The threshold uses the raw numeric values, without normalization across derivative orders. An initial curve is retained only when this error is at most 10; fitter refusals and over-limit initial draws are resampled.</p>
<p>To explore how errors grow, each retained start is passed to a coordinate-wise gradient-ascent search. The program perturbs fit points and handles using plus/minus trials, then follows the direction that increases the junction error. It records valid evaluated candidates until the per-curve limit <code>ns=__NS__</code> is reached, a candidate's error exceeds 10, or all coordinate steps are exhausted. Later candidates may exceed 10; only the initial curve is constrained to be at most 10.</p>
<p><b>Paired representations.</b> The fit-point result is the production fitter's pair of Bezier spans. Separately, the exact input-defined curve is reconstructed using 100-digit Decimal arithmetic from the fit points, handle tips, parameters, and continuity solve. A degree-9 unweighted B-spline with the same breaks and interior knot multiplicity 9-d is solved against the exact Bezier chain, rounded to binary64 control points, and converted to Bezier spans using SolidCraft's production knot-insertion path. Thus each plotted pair represents the same input curve as closely as this change of basis and rounding allow.</p>
<p><b>Measurements and reading the chart.</b> At each order k=0 through 9, each output's junction jump is left-span endpoint derivative minus right-span start derivative. The reported error is the L-infinity magnitude of the difference between that jump and the 100-digit input-defined reference jump; the alternate chart measure is raw jump magnitude. For k≤d the reference jump is zero, so the error is the smoothness defect. The spacing checkboxes filter by r bands. Table rows hold d and k fixed and include only k≤d. A case is one candidate snapshot, so one input curve can contribute up to <code>ns</code> cases; counts are not counts of independent curves.</p></section>
<div class="note"><b>What is compared.</b> For each derivative order k=0 through 9, compute the left span's endpoint derivative minus the right span's start derivative. The reference jump is calculated from the high-precision input-defined curve. The plotted comparison can show either (a) the raw jump magnitude or (b) the error in that jump relative to the reference. For k≤d the reference jump is zero, so jump error is the smoothness defect itself. For k>d, the source curve may intentionally have a jump, so error relative to the reference avoids calling intended nonsmoothness a representation error. Magnitudes are L∞ (largest absolute x/y component).</div>
<p class="meta">Interior knot multiplicity is 9-d, which gives mathematical C^d continuity for a degree-9 B-spline. The B-spline controls are obtained by a 100-digit least-squares solve of the exact knot-insertion basis map; the conversion residual before f64 rounding is __BASIS_RESIDUAL__. This is a paired representation experiment, not a fit-point-versus-control-point geometry-distance score.</p>
<p class="meta">Requested n=__N__ accepted starts per d, ns=__NS__, d=__D__; accepted curves=__CURVES__; candidate snapshots=__CANDIDATES__; paired span/order observations=__ROWS__; fitter refusals=__REFUSALS__; initial candidates rejected for error &gt;10=__INITIAL_REJECTIONS__; curves without a valid start=__FAILED__. Below the diagonal means the control-point path has a smaller smoothness error for the selected order/measure.</p>
<p><label>Derivative order <select id="order"></select></label><label>Measure <select id="measure"><option value="error">Error from input-defined reference jump</option><option value="gap">Raw junction jump magnitude</option></select></label></p>
<canvas id="chart"></canvas>
<p class="meta" id="description"></p>
<h2>Paired results by differentiability and derivative order</h2>
<table><thead><tr><th>d</th><th>order</th><th>median fit-point error</th><th>median control-point error</th><th>control path lower</th><th>ties</th></tr></thead><tbody>__TABLE__</tbody></table>
<script>
const points=__DATA__;
const colors={4:'#2563eb',5:'#059669',6:'#d97706',7:'#9333ea',8:'#dc2626'};
const orderSelect=document.getElementById('order'),measureSelect=document.getElementById('measure');
for(let k=0;k<=9;k++){const o=document.createElement('option');o.value=k;o.textContent=k;orderSelect.appendChild(o);}
orderSelect.value='1';
function draw(){
 const order=Number(orderSelect.value),measure=measureSelect.value;
 const xkey=measure==='gap'?'fit_gap':'fit_error',ykey=measure==='gap'?'control_gap':'control_error';
 const data=points.filter(p=>Number.isFinite(p[xkey][order])&&Number.isFinite(p[ykey][order]));
 const canvas=document.getElementById('chart'),ctx=canvas.getContext('2d'),dpr=window.devicePixelRatio||1;
 canvas.width=canvas.clientWidth*dpr;canvas.height=canvas.clientHeight*dpr;ctx.scale(dpr,dpr);
 const w=canvas.clientWidth,h=canvas.clientHeight,L=88,R=24,T=24,B=66;
 const positives=data.flatMap(p=>[p[xkey][order],p[ykey][order]]).filter(v=>v>0);
 const floor=positives.length?Math.min(...positives)/3:1e-300;
 const safe=v=>v>0?v:floor;
 const lx=data.map(p=>Math.log10(safe(p[xkey][order]))),ly=data.map(p=>Math.log10(safe(p[ykey][order])));
 let xmin=Math.min(...lx),xmax=Math.max(...lx),ymin=Math.min(...ly),ymax=Math.max(...ly);
 const pad=.08*(Math.max(xmax-xmin,ymax-ymin)||1);xmin-=pad;xmax+=pad;ymin-=pad;ymax+=pad;
 const X=v=>L+(Math.log10(safe(v))-xmin)/(xmax-xmin)*(w-L-R),Y=v=>h-B-(Math.log10(safe(v))-ymin)/(ymax-ymin)*(h-T-B);
 ctx.strokeStyle='#d7dce2';ctx.fillStyle='#20262e';ctx.font='12px system-ui';
 for(let i=0;i<=6;i++){const xv=xmin+(xmax-xmin)*i/6,px=L+(w-L-R)*i/6;ctx.beginPath();ctx.moveTo(px,T);ctx.lineTo(px,h-B);ctx.stroke();ctx.fillText('10^'+xv.toFixed(1),px-18,h-B+20);const yv=ymin+(ymax-ymin)*i/6,py=h-B-(h-T-B)*i/6;ctx.beginPath();ctx.moveTo(L,py);ctx.lineTo(w-R,py);ctx.stroke();ctx.fillText('10^'+yv.toFixed(1),5,py+4);}
 ctx.strokeStyle='#27313a';ctx.beginPath();ctx.moveTo(L,T);ctx.lineTo(L,h-B);ctx.lineTo(w-R,h-B);ctx.stroke();
 const low=Math.max(10**xmin,10**ymin),high=Math.min(10**xmax,10**ymax);
 if(low<high){ctx.strokeStyle='#58616b';ctx.setLineDash([6,4]);ctx.beginPath();ctx.moveTo(X(low),Y(low));ctx.lineTo(X(high),Y(high));ctx.stroke();ctx.setLineDash([]);}
 for(const p of data){ctx.fillStyle=colors[p.d]||'#111';ctx.globalAlpha=.5;ctx.beginPath();ctx.arc(X(p[xkey][order]),Y(p[ykey][order]),3,0,Math.PI*2);ctx.fill();}
 ctx.globalAlpha=1;ctx.fillStyle='#20262e';ctx.textAlign='center';ctx.fillText(measure==='gap'?'Fit-point raw junction gap (L∞)':'Fit-point error from reference jump (L∞)',(L+w-R)/2,h-15);
 ctx.save();ctx.translate(18,(T+h-B)/2);ctx.rotate(-Math.PI/2);ctx.fillText(measure==='gap'?'Control-point raw junction gap (L∞)':'Control-point error from reference jump (L∞)',0,0);ctx.restore();
 const lower=data.filter(p=>p[ykey][order]<p[xkey][order]).length,tie=data.filter(p=>p[ykey][order]===p[xkey][order]).length;
 document.getElementById('description').textContent=`Order ${order}: control-point output is lower for ${lower}/${data.length} paired cases (${(100*lower/Math.max(1,data.length)).toFixed(1)}%); ${tie} ties. Colors: d=4 blue, 5 green, 6 amber, 7 purple, 8 red. Zero values are placed at the plotted floor.`;
}
orderSelect.addEventListener('change',draw);measureSelect.addEventListener('change',draw);draw();
</script></body></html>'''
    for key, value in {
        "__N__": str(options.n), "__NS__": str(options.ns), "__D__": options.d,
        "__CURVES__": str(curve_count), "__INITIAL_REJECTIONS__": str(initial_error_rejections),
        "__SEED__": str(options.seed),
        "__CANDIDATES__": str(candidate_count), "__ROWS__": str(len(rows)),
        "__REFUSALS__": str(refusals), "__FAILED__": str(failed_curves),
        "__BASIS_RESIDUAL__": f"{float(max_basis_residual):.6e}",
        "__TABLE__": "".join(table), "__DATA__": payload,
    }.items():
        template = template.replace(key, value)
    return template


def add_spacing_breakdown(html: str, rows: list[dict]) -> str:
    labels = {key: label for key, label, _upper in SPACING_BANDS}
    band_order = {key: index for index, (key, _label, _upper) in enumerate(SPACING_BANDS)}
    candidates: dict[str, set[tuple[int, int]]] = defaultdict(set)
    groups: dict[tuple[str, int, int], list[dict]] = defaultdict(list)
    for row in rows:
        key = row["spacing_band"]
        candidates[key].add((row["curve"], row["candidate"]))
        if 1 <= row["order"] <= row["d"]:
            groups[(key, row["d"], row["order"])].append(row)

    controls = []
    for key, label, _upper in SPACING_BANDS:
        count = len(candidates.get(key, set()))
        if count:
            controls.append(
                f'<label><input class="band-toggle" type="checkbox" value="{key}" checked> {label} '
                f'<span class="count">({count:,} cases)</span></label>'
            )

    summary = []
    for (key, d, order), group in sorted(groups.items(), key=lambda item: (band_order[item[0][0]], item[0][1], item[0][2])):
        wins = sum(row["control_better"] for row in group)
        ties = sum(row["tie"] for row in group)
        summary.append(
            f"<tr><td>{labels[key]}</td><td>{d}</td><td>{order}</td><td>{len(group)}</td>"
            f"<td>{median(row['fit_error'] for row in group):.6e}</td>"
            f"<td>{median(row['control_error'] for row in group):.6e}</td>"
            f"<td>{wins}/{len(group)} ({wins / max(1, len(group)):.1%})</td><td>{ties}</td></tr>"
        )

    html = html.replace(
        "</style></head><body>",
        "fieldset{border:1px solid #d4d9df;margin:10px 0;padding:8px 10px}"
        "fieldset label{display:inline-block;margin:3px 12px 3px 0}.count{color:#59636e;font-size:.9em}"
        "</style></head><body>",
    )
    html = html.replace(
        '<p><label>Derivative order <select id="order"></select></label>',
        '<p>The interval ratio is max(h0,h1)/min(h0,h1), computed from each sample\'s two knot intervals. '
        'A ratio of 1 is exactly uniform spacing; the first band is near-uniform.</p>'
        '<p><label>Derivative order <select id="order"></select></label>',
    )
    html = html.replace(
        '<canvas id="chart"></canvas>',
        '<fieldset><legend>Show spacing bands by interval ratio</legend>' + "".join(controls) + '</fieldset>'
        '<canvas id="chart"></canvas>',
    )
    html = html.replace(
        '<h2>Paired results by differentiability and derivative order</h2>',
        '<h2>Continuity errors by spacing band</h2>'
        '<p class="meta">These rows include only k&lt;=d, where the input-defined source jump is zero. '
        'Each row holds differentiability d fixed so spacing bands can be compared at the same d and derivative order. '
        'Cases counts paired fit/control results at that derivative order. Median values are L-infinity errors in the junction jump.</p>'
        '<table><thead><tr><th>interval ratio band</th><th>d</th><th>order</th><th>cases</th>'
        '<th>median fit-point error</th><th>median control-point error</th><th>control path lower</th><th>ties</th>'
        '</tr></thead><tbody>' + "".join(summary) + '</tbody></table>'
        '<h2>Paired results by differentiability and derivative order</h2>',
    )
    html = html.replace(
        "const orderSelect=document.getElementById('order'),measureSelect=document.getElementById('measure');",
        "const orderSelect=document.getElementById('order'),measureSelect=document.getElementById('measure'),bandToggles=[...document.querySelectorAll('.band-toggle')];",
    )
    html = html.replace(
        "const data=points.filter(p=>Number.isFinite(p[xkey][order])&&Number.isFinite(p[ykey][order]));",
        "const selected=new Set(bandToggles.filter(box=>box.checked).map(box=>box.value));"
        "const data=points.filter(p=>selected.has(p.spacing_band)&&Number.isFinite(p[xkey][order])&&Number.isFinite(p[ykey][order]));",
    )
    html = html.replace(
        "const w=canvas.clientWidth,h=canvas.clientHeight,L=88,R=24,T=24,B=66;",
        "const w=canvas.clientWidth,h=canvas.clientHeight,L=88,R=24,T=24,B=66;"
        "if(!data.length){ctx.fillStyle='#20262e';ctx.font='15px system-ui';ctx.textAlign='center';"
        "ctx.fillText('No observations in the selected spacing bands.',w/2,h/2);"
        "document.getElementById('description').textContent='Select one or more spacing bands to show observations.';return;}",
    )
    html = html.replace(
        "ties. Colors: d=4 blue",
        "ties. Spacing bands: ${[...selected].join(', ') || 'none'}. Colors: d=4 blue",
    )
    html = html.replace(
        "orderSelect.addEventListener('change',draw);measureSelect.addEventListener('change',draw);draw();",
        "orderSelect.addEventListener('change',draw);measureSelect.addEventListener('change',draw);"
        "bandToggles.forEach(box=>box.addEventListener('change',draw));draw();",
    )
    return html


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=100, help="accepted initial curves per d value (default: 100)")
    parser.add_argument("--ns", type=int, default=100)
    parser.add_argument("--d", default="auto", choices=["auto", "4", "5", "6", "7", "8"])
    parser.add_argument("--seed", type=int, default=0x2777100C2)
    parser.add_argument("--out", type=Path, default=HERE / "c2_spline_smoothness_comparison.html")
    args = parser.parse_args()
    if args.n <= 0 or args.ns <= 0:
        parser.error("n and ns must be positive")

    with tempfile.TemporaryDirectory(prefix="solidcraft-c2-smoothness-") as temporary:
        directory = Path(temporary)
        raw_path = directory / "fit_samples.json"
        controls_path = directory / "control_inputs.json"
        converted_path = directory / "control_spans.json"
        target_dir = Path(tempfile.gettempdir()) / "solidcraft-c2-spline-target"
        command = ["cargo", "run", "--offline", "--manifest-path", str(MANIFEST), "--target-dir", str(target_dir), "--bin", "c2-spline-search", "--"]
        command += ["--n", str(args.n), "--ns", str(args.ns), "--d", args.d, "--seed", str(args.seed), "--raw-out", str(raw_path)]
        print("generating fit-point samples through the production fitter ...", flush=True)
        subprocess.run(command, cwd=ROOT, check=True)
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        fit_samples = raw["samples"]

        control_inputs = []
        source_spans = {}
        max_basis_residual = Decimal(0)
        with localcontext() as context:
            context.prec = PRECISION
            for index, sample in enumerate(fit_samples):
                exact_spans = reference.exact_source_controls(sample)[0]
                parameters = [reference.D(value) for value in sample["parameters"]]
                controls, knots, basis_residual = bspline_controls_for_reference(sample, exact_spans)
                max_basis_residual = max(max_basis_residual, basis_residual)
                key = (int(sample["curve"]), int(sample["candidate"]))
                source_spans[key] = exact_spans
                control_inputs.append({
                    "curve": key[0],
                    "candidate": key[1],
                    "d": int(sample["d"]),
                    "parameters": sample["parameters"],
                    "knots": [float(value) for value in knots],
                    "control_points": [[float(point[0]), float(point[1])] for point in controls],
                    "fit_spans": sample["spans"],
                })
                if (index + 1) % 500 == 0 or index + 1 == len(fit_samples):
                    print(f"high-precision B-spline changes of basis={index + 1}/{len(fit_samples)}", flush=True)
        controls_path.write_text(json.dumps(control_inputs, separators=(",", ":")), encoding="utf-8")

        command = ["cargo", "run", "--offline", "--manifest-path", str(MANIFEST), "--target-dir", str(target_dir), "--bin", "control_spans", "--", "--input", str(controls_path), "--output", str(converted_path)]
        print("converting rounded control splines through SolidCraft's production B-spline path ...", flush=True)
        subprocess.run(command, cwd=ROOT, check=True)
        converted = json.loads(converted_path.read_text(encoding="utf-8"))

        with localcontext() as context:
            context.prec = PRECISION
            rows = make_points(fit_samples, converted)
    degrees = list(range(4, 9)) if args.d == "auto" else [int(args.d)]
    initial_samples = [sample for sample in fit_samples if int(sample["candidate"]) == 0]
    expected_curves = args.n * len(degrees)
    if len(initial_samples) != expected_curves:
        raise ArithmeticError(f"generator returned {len(initial_samples)} initial curves; expected {expected_curves}")
    if any(float(sample["junction_error"]) > 10.0 for sample in initial_samples):
        raise ArithmeticError("generator returned an initial curve above the error limit of 10")
    if any(sum(int(sample["d"]) == degree for sample in initial_samples) != args.n for degree in degrees):
        raise ArithmeticError("generator did not return the requested initial curve count for every d")
    args.d = "4..=8" if args.d == "auto" else args.d
    html = render_html(
        rows,
        args,
        len(fit_samples),
        len({int(sample["curve"]) for sample in initial_samples}),
        int(raw["fitter_refusals"]),
        int(raw["curves_without_start"]),
        int(raw["initial_error_rejections"]),
        max_basis_residual,
    )
    html = add_spacing_breakdown(html, rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(html, encoding="utf-8")
    print(f"wrote {len(rows)} paired derivative-order observations to {args.out}")


if __name__ == "__main__":
    main()
