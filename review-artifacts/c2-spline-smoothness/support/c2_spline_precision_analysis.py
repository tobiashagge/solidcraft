#!/usr/bin/env python3
"""Empirical per-span control representation and derivative precision analysis."""

from __future__ import annotations

import argparse
import json
import math
import os
import struct
import subprocess
import tempfile
from collections import defaultdict
from decimal import Decimal, localcontext
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[3]
WORKER = Path(__file__).resolve().parent / "c2-spline-search" / "Cargo.toml"
DEGREE = 9
JET_ORDER = 4
MAX_LOCAL_STEPS = 10_000
PRECISION = 100


def D(value: float | int) -> Decimal:
    return Decimal.from_float(float(value)) if isinstance(value, float) else Decimal(value)


def choose(n: int, k: int) -> int:
    if k < 0 or k > n:
        return 0
    return math.comb(n, k)


def falling(n: int, k: int) -> int:
    value = 1
    for i in range(k):
        value *= n - i
    return value


def handle_derivative(point: Decimal, tip: Decimal, order: int, at_final: bool) -> Decimal:
    offset = point - tip if at_final and order % 2 else tip - point
    return offset * (3**order)


def hermite_controls(start: Decimal, end: Decimal, start_jets: list[Decimal], end_jets: list[Decimal], interval: Decimal) -> list[Decimal]:
    controls: list[Decimal | None] = [None] * (DEGREE + 1)
    controls[0] = start
    controls[DEGREE] = end
    for order in range(1, JET_ORDER + 1):
        value = start_jets[order - 1] * (interval**order) / falling(DEGREE, order)
        for i in range(order):
            control = controls[i]
            assert control is not None
            sign = 1 if (order - i) % 2 == 0 else -1
            value -= control * (sign * choose(order, i))
        controls[order] = value
    for order in range(1, JET_ORDER + 1):
        value = end_jets[order - 1] * (interval**order) / falling(DEGREE, order)
        for i in range(order):
            control = controls[DEGREE - i]
            assert control is not None
            sign = 1 if i % 2 == 0 else -1
            value -= control * (sign * choose(order, i))
        controls[DEGREE - order] = value if order % 2 == 0 else -value
    return [value for value in controls if value is not None]


def endpoint_derivative(controls: list[Decimal], order: int, at_end: bool, interval: Decimal) -> Decimal:
    value = Decimal(0)
    for i in range(order + 1):
        if at_end:
            control = controls[DEGREE - i]
            sign = 1 if i % 2 == 0 else -1
        else:
            control = controls[i]
            sign = 1 if (order - i) % 2 == 0 else -1
        value += control * (sign * choose(order, i))
    return value * falling(DEGREE, order) / (interval**order)


def solve_linear(matrix: list[list[Decimal]], rhs: list[Decimal]) -> list[Decimal]:
    size = len(rhs)
    if size == 0:
        return []
    a = [row[:] for row in matrix]
    b = rhs[:]
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(a[row][column]))
        if a[pivot][column] == 0:
            raise ArithmeticError("singular exact continuity system")
        a[column], a[pivot] = a[pivot], a[column]
        b[column], b[pivot] = b[pivot], b[column]
        divisor = a[column][column]
        for j in range(column, size):
            a[column][j] /= divisor
        b[column] /= divisor
        for row in range(size):
            if row == column:
                continue
            factor = a[row][column]
            if factor == 0:
                continue
            for j in range(column, size):
                a[row][j] -= factor * a[column][j]
            b[row] -= factor * b[column]
    return b


def exact_source_controls(sample: dict) -> tuple[list[list[list[Decimal]]], list[list[list[Decimal]]]]:
    points = [[D(component) for component in point] for point in sample["points"]]
    handles = [[[D(component) for component in tip] for tip in row] for row in sample["handles"]]
    parameters = [D(value) for value in sample["parameters"]]
    intervals = [parameters[1] - parameters[0], parameters[2] - parameters[1]]
    d = int(sample["d"])
    all_jets: list[list[list[Decimal]]] = []
    for point_index, (point, row) in enumerate(zip(points, handles)):
        at_final = point_index == len(points) - 1
        jets = []
        for order, tip in enumerate(row, start=1):
            jets.append([handle_derivative(point[axis], tip[axis], order, at_final) for axis in range(2)])
        all_jets.append(jets)

    hidden_orders = list(range(JET_ORDER, JET_ORDER - max(0, d - JET_ORDER), -1))
    resolved_mid = [all_jets[1][order - 1][:] for order in range(1, JET_ORDER + 1)]

    def continuity_residual(mid_axis: list[Decimal], axis: int) -> list[Decimal]:
        middle = [jets[:] for jets in all_jets[1]]
        for order, value in enumerate(mid_axis, start=1):
            middle[order - 1][axis] = value
        left = hermite_controls(points[0][axis], points[1][axis], [v[axis] for v in all_jets[0]], [v[axis] for v in middle], intervals[0])
        right = hermite_controls(points[1][axis], points[2][axis], [v[axis] for v in middle], [v[axis] for v in all_jets[2]], intervals[1])
        return [endpoint_derivative(left, order, True, intervals[0]) - endpoint_derivative(right, order, False, intervals[1]) for order in range(JET_ORDER + 1, d + 1)]

    if hidden_orders:
        for axis in range(2):
            base = [all_jets[1][order - 1][axis] for order in range(1, JET_ORDER + 1)]
            for order in hidden_orders:
                base[order - 1] = Decimal(0)
            constant = continuity_residual(base, axis)
            columns = []
            for order in hidden_orders:
                unit = base[:]
                unit[order - 1] = Decimal(1)
                column = continuity_residual(unit, axis)
                columns.append([column[row] - constant[row] for row in range(len(constant))])
            matrix = [[columns[column][row] for column in range(len(columns))] for row in range(len(constant))]
            solved = solve_linear(matrix, [-value for value in constant])
            for order, value in zip(hidden_orders, solved):
                all_jets[1][order - 1][axis] = value

    result = []
    for span_index in range(2):
        controls_by_axis = []
        for axis in range(2):
            controls_by_axis.append(
                hermite_controls(
                    points[span_index][axis],
                    points[span_index + 1][axis],
                    [v[axis] for v in all_jets[span_index]],
                    [v[axis] for v in all_jets[span_index + 1]],
                    intervals[span_index],
                )
            )
        result.append([[controls_by_axis[0][i], controls_by_axis[1][i]] for i in range(DEGREE + 1)])
    return result, all_jets


def controls_from_handles(points_data: list, handle_data: list, intervals: list) -> list[list[list[Decimal]]]:
    points = [[D(component) for component in point] for point in points_data]
    handles = [[[D(component) for component in tip] for tip in row] for row in handle_data]
    spans = []
    for span_index in range(2):
        derivative_rows = []
        for point_index in (span_index, span_index + 1):
            at_final = point_index == 2
            row = []
            for order, tip in enumerate(handles[point_index], start=1):
                row.append([handle_derivative(points[point_index][axis], tip[axis], order, at_final) for axis in range(2)])
            derivative_rows.append(row)
        interval = D(intervals[span_index])
        axes = [
            hermite_controls(
                points[span_index][axis], points[span_index + 1][axis],
                [item[axis] for item in derivative_rows[0]],
                [item[axis] for item in derivative_rows[1]], interval,
            )
            for axis in range(2)
        ]
        spans.append([[axes[0][i], axes[1][i]] for i in range(DEGREE + 1)])
    return spans


def next_up(value: float) -> float:
    if math.isnan(value) or value == math.inf:
        return value
    if value == 0.0:
        return math.ldexp(1.0, -1074)
    bits = struct.unpack(">Q", struct.pack(">d", value))[0]
    bits = bits + 1 if value > 0 else bits - 1
    return struct.unpack(">d", struct.pack(">Q", bits))[0]


def next_down(value: float) -> float:
    if math.isnan(value) or value == -math.inf:
        return value
    if value == 0.0:
        return -math.ldexp(1.0, -1074)
    bits = struct.unpack(">Q", struct.pack(">d", value))[0]
    bits = bits - 1 if value > 0 else bits + 1
    return struct.unpack(">d", struct.pack(">Q", bits))[0]


def local_ulp(value: Decimal) -> Decimal:
    rounded = float(value)
    if not math.isfinite(rounded):
        return Decimal(0)
    return max(abs(D(next_up(rounded)) - D(rounded)), abs(D(rounded) - D(next_down(rounded))))


def derivative_coefficient(order: int, at_end: bool, control_index: int, interval: Decimal) -> Decimal:
    if at_end:
        i = DEGREE - control_index
        if i < 0 or i > order:
            return Decimal(0)
        sign = 1 if i % 2 == 0 else -1
    else:
        i = control_index
        if i < 0 or i > order:
            return Decimal(0)
        sign = 1 if (order - i) % 2 == 0 else -1
    return Decimal(sign * choose(order, i) * falling(DEGREE, order)) / (interval**order)


def build_metrics(target_controls: list[list[Decimal]], interval: Decimal, d: int) -> list[dict]:
    metrics = []
    for at_end in (False, True):
        for order in range(1, d + 1):
            for axis in range(2):
                target = endpoint_derivative([point[axis] for point in target_controls], order, at_end, interval)
                sigma_sq = Decimal(0)
                bound = Decimal(0)
                coeffs = []
                all_coeffs = []
                for index in range(DEGREE + 1):
                    coefficient = derivative_coefficient(order, at_end, index, interval)
                    if coefficient == 0:
                        continue
                    all_coeffs.append((index, axis, coefficient))
                    if index in (0, DEGREE):
                        continue
                    step = local_ulp(target_controls[index][axis])
                    coeffs.append((index, axis, coefficient))
                    sigma_sq += (coefficient * step) ** 2 / Decimal(12)
                    bound += abs(coefficient * step) / Decimal(2)
                sigma = sigma_sq.sqrt() if sigma_sq > 0 else Decimal(1)
                metrics.append({
                    "target": target,
                    "sigma": sigma,
                    "bound": bound,
                    "coeffs": coeffs,
                    "all_coeffs": all_coeffs,
                    "at_end": at_end,
                    "order": order,
                    "axis": axis,
                })
    return metrics


def measure(controls: list[list[float]], metrics: list[dict], interval: Decimal) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    squared = Decimal(0)
    max_residual = Decimal(0)
    max_bound_ratio = Decimal(0)
    max_bound = Decimal(0)
    count = len(metrics)
    exact_controls = [[D(value) for value in point] for point in controls]
    for metric in metrics:
        actual = sum((exact_controls[index][axis] * coefficient for index, axis, coefficient in metric["all_coeffs"]), Decimal(0))
        residual = actual - metric["target"]
        normalized = residual / metric["sigma"]
        squared += normalized * normalized
        max_residual = max(max_residual, abs(residual))
        max_bound = max(max_bound, metric["bound"])
        if metric["bound"] > 0:
            max_bound_ratio = max(max_bound_ratio, abs(residual) / metric["bound"])
        elif residual != 0:
            max_bound_ratio = Decimal("Infinity")
    normalized_rms = (squared / count).sqrt() if count else Decimal(0)
    return normalized_rms, max_residual, max_bound_ratio, max_bound


def locally_minimize(controls: list[list[float]], metrics: list[dict], interval: Decimal) -> tuple[list[list[float]], Decimal, Decimal, Decimal, Decimal, int]:
    best = [point[:] for point in controls]
    best_score, best_residual, best_bound_ratio, best_bound = measure(best, metrics, interval)
    steps = 0
    while steps < MAX_LOCAL_STEPS:
        improvement = None
        for control_index in range(1, DEGREE):
            for axis in range(2):
                for direction in (-1, 1):
                    if steps >= MAX_LOCAL_STEPS:
                        break
                    value = best[control_index][axis]
                    candidate_value = next_down(value) if direction < 0 else next_up(value)
                    if not math.isfinite(candidate_value) or candidate_value == value:
                        continue
                    candidate = [point[:] for point in best]
                    candidate[control_index][axis] = candidate_value
                    score, residual, bound_ratio, bound = measure(candidate, metrics, interval)
                    steps += 1
                    if score < best_score and (improvement is None or score < improvement[1]):
                        improvement = (candidate, score, residual, bound_ratio, bound)
                if steps >= MAX_LOCAL_STEPS:
                    break
            if steps >= MAX_LOCAL_STEPS:
                break
        if improvement is None:
            break
        best, best_score, best_residual, best_bound_ratio, best_bound = improvement
    return best, best_score, best_residual, best_bound_ratio, best_bound, steps


def analyze_sample(sample: dict) -> list[dict]:
    exact_controls, source_jets = exact_source_controls(sample)
    parameters = [D(value) for value in sample["parameters"]]
    exact_intervals = [parameters[1] - parameters[0], parameters[2] - parameters[1]]
    resolved_controls = controls_from_handles(sample["points"], sample["resolved_handles"], exact_intervals)
    spans = sample["spans"]
    intervals = exact_intervals
    results = []
    for span_index in range(2):
        target = exact_controls[span_index]
        resolved_target = resolved_controls[span_index]
        actual = [[float(value) for value in point] for point in spans[span_index]]
        metrics = build_metrics(target, intervals[span_index], int(sample["d"]))
        resolved_metrics = build_metrics(resolved_target, intervals[span_index], int(sample["d"]))
        raw_score, raw_residual, raw_bound_ratio, raw_bound = measure(actual, metrics, intervals[span_index])
        conversion_score, conversion_residual, conversion_bound_ratio, conversion_bound = measure(actual, resolved_metrics, intervals[span_index])
        best, best_score, best_residual, best_bound_ratio, best_bound, steps = locally_minimize(actual, metrics, intervals[span_index])
        nearest = [[float(value) for value in point] for point in target]
        nearest[0] = actual[0][:]
        nearest[-1] = actual[-1][:]
        nearest_score, nearest_residual, nearest_bound_ratio, nearest_bound = measure(nearest, metrics, intervals[span_index])
        results.append({
            "curve": int(sample["curve"]),
            "candidate": int(sample["candidate"]),
            "d": int(sample["d"]),
            "span": span_index,
            "junction_error": float(sample["junction_error"]),
            "raw_score": float(raw_score),
            "best_score": float(best_score),
            "nearest_score": float(nearest_score),
            "raw_residual": float(raw_residual),
            "best_residual": float(best_residual),
            "nearest_residual": float(nearest_residual),
            "raw_bound_ratio": float(raw_bound_ratio),
            "best_bound_ratio": float(best_bound_ratio),
            "nearest_bound_ratio": float(nearest_bound_ratio),
            "conversion_score": float(conversion_score),
            "conversion_residual": float(conversion_residual),
            "conversion_bound_ratio": float(conversion_bound_ratio),
            "conversion_bound": float(conversion_bound),
            "envelope": float(raw_bound),
            "observed": float(raw_residual),
            "best_envelope": float(best_bound),
            "nearest_envelope": float(nearest_bound),
            "local_steps": steps,
            "improved": best_score < raw_score,
            "within_rounding_envelope": raw_bound_ratio <= 1,
            "conversion_within_rounding_envelope": conversion_bound_ratio <= 1,
            "solver_delta": float(max(
                abs(source_jets[1][order][axis] - handle_derivative(
                    D(sample["points"][1][axis]), D(sample["resolved_handles"][1][order][axis]), order + 1, False
                ))
                for order in range(JET_ORDER)
                for axis in range(2)
            )),
        })
    return results


def render_html(rows: list[dict], options: argparse.Namespace, refusals: int, failed_curves: int) -> str:
    payload = json.dumps(rows, separators=(",", ":"))
    groups: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row["d"]].append(row)
    by_degree = []
    for d, group in sorted(groups.items()):
        compatible = sum(row["within_rounding_envelope"] for row in group)
        conversion_compatible = sum(row["conversion_within_rounding_envelope"] for row in group)
        improved = sum(row["improved"] for row in group)
        by_degree.append(f"<tr><td>{d}</td><td>{len(group)}</td><td>{improved}/{len(group)}</td><td>{compatible}/{len(group)} ({compatible / max(1, len(group)):.1%})</td><td>{conversion_compatible}/{len(group)} ({conversion_compatible / max(1, len(group)):.1%})</td></tr>")
    compatible = sum(row["within_rounding_envelope"] for row in rows)
    conversion_compatible = sum(row["conversion_within_rounding_envelope"] for row in rows)
    improved = sum(row["improved"] for row in rows)
    capped = sum(row["local_steps"] >= MAX_LOCAL_STEPS for row in rows)
    max_solver_delta = max((row["solver_delta"] for row in rows), default=0.0)
    points = sum(1 for row in rows)
    template = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fit-point spline control representation study</title>
<style>
body{font:15px system-ui,sans-serif;max-width:1180px;margin:24px auto;padding:0 18px;color:#20262e}h1{font-size:1.5rem}h2{font-size:1.15rem;margin-top:30px}.meta{color:#4a5562;line-height:1.5}canvas{display:block;width:100%;height:470px;border:1px solid #d4d9df;background:#fff}.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}@media(max-width:850px){.grid{grid-template-columns:1fr}}table{border-collapse:collapse;margin:12px 0}td,th{border:1px solid #d4d9df;padding:6px 10px;text-align:right}td:first-child,th:first-child{text-align:left}.note{background:#f2f5f8;padding:12px 14px;border-radius:5px}
</style></head><body>
<h1>Fit-point spline span representation study</h1>
<p class="meta">Each point represents one returned degree-9 Bezier span. Its target is a 100-digit Decimal reconstruction of the real Hermite span defined by the generated binary64 fit points, derivative-handle tips, parameter intervals, and requested continuity solve. “100-digit” means 100 significant decimal digits of arithmetic precision: each binary64 input is imported exactly, intermediate Decimal results use that context, and plotted summary values are converted back to binary64. The two spans are analyzed independently.</p>
<div class="note"><b>Local best check.</b> The objective is the RMS of endpoint derivative residuals, orders 1 through d, normalized by the standard deviation induced by independent uniform half-ULP rounding of the 100-digit reference's internal control coordinates. The search keeps the two fit-point endpoint controls fixed and tests one adjacent binary64 value up or down for each internal control coordinate. It greedily accepts the neighbor with the lowest objective, stopping at a one-ULP coordinate-wise local minimum or after 10000 trial evaluations.</div>
<div class="note"><b>Rounding compatibility.</b> The component envelope is one half times the sum of absolute derivative sensitivities times the reference control-coordinate ULPs. A span is counted when every component residual fits inside its own envelope. This is a necessary, not sufficient, condition for one shared control-coordinate rounding vector to explain the full residual. We report it twice: against the input-defined 100-digit reference, and against a 100-digit Hermite reconstruction built from the production fitter's returned resolved derivative handles. The second isolates the final span-construction/rounding stage; the first includes continuity-solver error too. Each percentage is an empirical rate over this generator's samples, not a posterior probability. The envelope models final control-coordinate quantization and does not bound earlier arithmetic.</div>
<p class="meta">Requested n=__N__, ns=__NS__, d=__D__; generated span samples=__COUNT__; fitter refusals=__REFUSALS__; curves without a valid start=__FAILED__. Local searches improved __IMPROVED__ spans; __CAPPED__ reached the step limit. Input-defined half-ULP compatibility: __COMPATIBLE__ / __COUNT__ (__RATE__). Post-solve conversion compatibility: __CONVERSION_COMPATIBLE__ / __COUNT__ (__CONVERSION_RATE__). Maximum difference between 100-digit input-solved and returned interior derivative handles: __SOLVER_DELTA__.</p>
<div class="grid"><section><h2>Returned control assignment vs local minimum</h2><canvas id="best"></canvas></section><section><h2>Observed residual vs half-ULP envelope</h2><canvas id="envelope"></canvas></section></div>
<p class="meta">Left chart: x is the returned span's normalized derivative-residual RMS; y is the local minimum after control-point search. Points below the diagonal improved. Right chart: y is the worst component residual divided by that component's half-ULP bound, using the returned resolved derivative handles as the post-solve reference. Values at or below 1 are not ruled out by the componentwise final-conversion bound; they do not prove that one joint rounding perturbation produces the observed residual.</p>
<h2>Results by continuity</h2><table><thead><tr><th>d</th><th>span samples</th><th>locally improved</th><th>input-defined compatible</th><th>conversion compatible</th></tr></thead><tbody>__TABLE__</tbody></table>
<script>
const points = __DATA__;
const colors={4:'#2563eb',5:'#059669',6:'#d97706',7:'#9333ea',8:'#dc2626'};
function scatter(id,xkey,ykey,labelx,labely,thresholdY){
 const c=document.getElementById(id),ctx=c.getContext('2d'),dpr=window.devicePixelRatio||1;
 c.width=c.clientWidth*dpr;c.height=c.clientHeight*dpr;ctx.scale(dpr,dpr);
 const w=c.clientWidth,h=c.clientHeight,L=78,R=18,T=28,B=62;
 const data=points.filter(p=>p[xkey]>0&&p[ykey]>0&&Number.isFinite(p[xkey])&&Number.isFinite(p[ykey]));if(!data.length)return;
 const lx=data.map(p=>Math.log10(p[xkey])),ly=data.map(p=>Math.log10(p[ykey]));
 let xmin=Math.min(...lx),xmax=Math.max(...lx),ymin=Math.min(...ly),ymax=Math.max(...ly);
 if(thresholdY){ymin=Math.min(ymin,Math.log10(thresholdY));ymax=Math.max(ymax,Math.log10(thresholdY));}
 const pad=.08*(Math.max(xmax-xmin,ymax-ymin)||1);xmin-=pad;xmax+=pad;ymin-=pad;ymax+=pad;
 const X=v=>L+(Math.log10(v)-xmin)/(xmax-xmin)*(w-L-R),Y=v=>h-B-(Math.log10(v)-ymin)/(ymax-ymin)*(h-T-B);
 ctx.strokeStyle='#d7dce2';ctx.fillStyle='#20262e';ctx.lineWidth=1;ctx.font='12px system-ui';
 for(let i=0;i<=5;i++){const xv=xmin+(xmax-xmin)*i/5,px=L+(w-L-R)*i/5;ctx.beginPath();ctx.moveTo(px,T);ctx.lineTo(px,h-B);ctx.stroke();ctx.fillText('10^'+xv.toFixed(1),px-18,h-B+20);const yv=ymin+(ymax-ymin)*i/5,py=h-B-(h-T-B)*i/5;ctx.beginPath();ctx.moveTo(L,py);ctx.lineTo(w-R,py);ctx.stroke();ctx.fillText('10^'+yv.toFixed(1),4,py+4);}
 ctx.strokeStyle='#263238';ctx.beginPath();ctx.moveTo(L,T);ctx.lineTo(L,h-B);ctx.lineTo(w-R,h-B);ctx.stroke();
 const lo=Math.max(10**xmin,10**ymin),hi=Math.min(10**xmax,10**ymax);if(id==='best'&&lo<hi){ctx.strokeStyle='#6b7280';ctx.setLineDash([5,4]);ctx.beginPath();ctx.moveTo(X(lo),Y(lo));ctx.lineTo(X(hi),Y(hi));ctx.stroke();ctx.setLineDash([]);}
 if(thresholdY){ctx.strokeStyle='#111827';ctx.setLineDash([3,4]);ctx.beginPath();ctx.moveTo(L,Y(thresholdY));ctx.lineTo(w-R,Y(thresholdY));ctx.stroke();ctx.setLineDash([]);}
 for(const p of data){ctx.fillStyle=colors[p.d]||'#111';ctx.globalAlpha=.55;ctx.beginPath();ctx.arc(X(p[xkey]),Y(p[ykey]),3,0,Math.PI*2);ctx.fill();}
 ctx.globalAlpha=1;ctx.fillStyle='#20262e';ctx.textAlign='center';ctx.fillText(labelx,(L+w-R)/2,h-14);ctx.save();ctx.translate(18,(T+h-B)/2);ctx.rotate(-Math.PI/2);ctx.fillText(labely,0,0);ctx.restore();
}
scatter('best','raw_score','best_score','Returned normalized derivative residual RMS','Locally minimized normalized residual RMS');
scatter('envelope','raw_score','conversion_bound_ratio','Returned normalized derivative residual RMS','Worst component residual / half-ULP bound',1);
</script></body></html>'''
    for key, value in {
        "__N__": str(options.n), "__NS__": str(options.ns), "__D__": options.d,
        "__COUNT__": str(points), "__REFUSALS__": str(refusals), "__FAILED__": str(failed_curves),
        "__IMPROVED__": str(improved), "__CAPPED__": str(capped), "__COMPATIBLE__": str(compatible),
        "__RATE__": f"{compatible / max(1, points):.1%}",
        "__CONVERSION_COMPATIBLE__": str(conversion_compatible),
        "__CONVERSION_RATE__": f"{conversion_compatible / max(1, points):.1%}",
        "__SOLVER_DELTA__": f"{max_solver_delta:.6e}",
        "__TABLE__": "".join(by_degree), "__DATA__": payload,
    }.items():
        template = template.replace(key, value)
    return template


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=100)
    parser.add_argument("--ns", type=int, default=100)
    parser.add_argument("--d", default="auto", choices=["auto", "4", "5", "6", "7", "8"])
    parser.add_argument("--seed", type=int, default=0x2777100C2)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "c2_spline_precision_analysis.html")
    args = parser.parse_args()
    if args.n <= 0 or args.ns <= 0:
        parser.error("n and ns must be positive")

    d_label = "random 4..=8" if args.d == "auto" else args.d
    with tempfile.TemporaryDirectory(prefix="solidcraft-c2-precision-") as temporary:
        raw_path = Path(temporary) / "samples.json"
        target_dir = Path(tempfile.gettempdir()) / "solidcraft-c2-spline-target"
        command = ["cargo", "run", "--offline", "--manifest-path", str(WORKER), "--target-dir", str(target_dir), "--"]
        command += ["--n", str(args.n), "--ns", str(args.ns), "--d", args.d, "--seed", str(args.seed), "--raw-out", str(raw_path)]
        print("running production fitter search ...", flush=True)
        subprocess.run(command, cwd=ROOT, check=True)
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        samples = raw["samples"]
        refusals = int(raw["fitter_refusals"])
        failed_curves = int(raw["curves_without_start"])

    rows: list[dict] = []
    with localcontext() as context:
        context.prec = PRECISION
        for index, sample in enumerate(samples):
            rows.extend(analyze_sample(sample))
            if (index + 1) % 250 == 0 or index + 1 == len(samples):
                print(f"high-precision span analyses={len(rows)}/{len(samples) * 2}", flush=True)

    html = render_html(rows, args, refusals, failed_curves)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(html, encoding="utf-8")
    compatible = sum(row["within_rounding_envelope"] for row in rows)
    improved = sum(row["improved"] for row in rows)
    capped = sum(row["local_steps"] >= MAX_LOCAL_STEPS for row in rows)
    print(f"wrote {len(rows)} per-span results to {args.out}")
    print(f"locally improved={improved}/{len(rows)}; within half-ULP envelope={compatible}/{len(rows)} ({compatible / max(1, len(rows)):.1%}); capped={capped}")


if __name__ == "__main__":
    main()
