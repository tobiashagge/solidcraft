use cad_values::Vec2;
use serde_json::{Value, json};
use solidcraft_kernel::curves::fit_point_spline_beziers_with_parameters;
use std::error::Error;
use std::fs;
use std::path::PathBuf;
use std::process::ExitCode;

const DEGREE: usize = 9;
const HANDLE_ORDERS: usize = 4;
const STOP_ERROR: f64 = 10.0;
const MAX_INITIAL_ATTEMPTS: usize = 10_000;

struct Options {
    n: usize,
    ns: usize,
    fixed_d: Option<usize>,
    seed: u64,
    raw_out: PathBuf,
}

#[derive(Clone)]
struct SplineInput {
    points: Vec<Vec2>,
    handles: Vec<Vec<Vec2>>,
    intervals: [f64; 2],
    parameters: [f64; 3],
    local_scale: f64,
}

#[derive(Clone)]
struct Evaluation {
    error: f64,
    order: usize,
    spans: Vec<Vec<Vec2>>,
    resolved_handles: Vec<Vec<Vec2>>,
}

struct Candidate {
    input: SplineInput,
    evaluation: Evaluation,
}

struct Sample {
    curve: usize,
    candidate: usize,
    d: usize,
    evaluation: Evaluation,
    input: SplineInput,
}

#[derive(Clone, Copy)]
enum Coordinate {
    Point { index: usize, axis: usize },
    Handle { row: usize, slot: usize, axis: usize },
}

struct Rng {
    state: u64,
}

impl Rng {
    fn new(seed: u64) -> Self {
        Self { state: if seed == 0 { 0x9e37_79b9_7f4a_7c15 } else { seed } }
    }

    fn next_u64(&mut self) -> u64 {
        self.state = self.state.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut value = self.state;
        value = (value ^ (value >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        value = (value ^ (value >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        value ^ (value >> 31)
    }

    fn unit(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64) * (1.0 / 9_007_199_254_740_992.0)
    }

    fn range(&mut self, low: f64, high: f64) -> f64 {
        low + (high - low) * self.unit()
    }

    fn signed(&mut self) -> f64 {
        self.range(-1.0, 1.0)
    }

    fn log_range(&mut self, low: f64, high: f64) -> f64 {
        10.0_f64.powf(self.range(low.log10(), high.log10()))
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("c2-spline-search: {error}");
            ExitCode::from(2)
        }
    }
}

fn run() -> Result<(), Box<dyn Error>> {
    let options = parse_options()?;
    if options.n == 0 || options.ns == 0 {
        return Err("n and ns must both be positive".into());
    }

    let mut rng = Rng::new(options.seed);
    let mut samples = Vec::new();
    let mut refusals = 0usize;
    let mut initial_error_rejections = 0usize;
    let degrees: Vec<usize> = options.fixed_d.map_or_else(|| (4..=8).collect(), |d| vec![d]);
    let mut curve = 0usize;
    for d in degrees.iter().copied() {
        for within_degree in 0..options.n {
            if !search_curve(curve, d, options.ns, &mut rng, &mut samples, &mut refusals, &mut initial_error_rejections) {
                return Err(format!(
                    "could not produce an initial d={d} curve with junction error <= {STOP_ERROR} after {MAX_INITIAL_ATTEMPTS} draws"
                )
                .into());
            }
            curve += 1;
            if (within_degree + 1) % 10 == 0 || within_degree + 1 == options.n {
                println!(
                    "d={d} curves={}/{} candidates={} initial_error_rejections={}",
                    within_degree + 1,
                    options.n,
                    samples.len(),
                    initial_error_rejections
                );
            }
        }
    }

    let serialized: Vec<Value> = samples.iter().map(sample_json).collect();
    if let Some(parent) = options.raw_out.parent().filter(|path| !path.as_os_str().is_empty()) {
        fs::create_dir_all(parent)?;
    }
    let raw = json!({
        "samples": serialized,
        "degrees": degrees,
        "curves_per_d": options.n,
        "fitter_refusals": refusals,
        "initial_error_rejections": initial_error_rejections,
        "curves_without_start": 0
    });
    fs::write(&options.raw_out, serde_json::to_vec(&raw)?)?;
    println!(
        "wrote {} spline candidates ({} spans) to {}; fitter refusals={}; over-limit initial draws rejected={}",
        samples.len(),
        samples.len() * 2,
        options.raw_out.display(),
        refusals,
        initial_error_rejections
    );
    Ok(())
}

fn parse_options() -> Result<Options, Box<dyn Error>> {
    let mut options = Options {
        n: 100,
        ns: 100,
        fixed_d: None,
        seed: 0x2777_100c_2,
        raw_out: PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("raw_c2_spline_samples.json"),
    };
    let mut args = std::env::args().skip(1);
    while let Some(flag) = args.next() {
        if flag == "--help" || flag == "-h" {
            println!(
                "Usage: c2-spline-search [--n N_PER_D] [--ns NS] [--d auto|4|5|6|7|8] [--seed U64] [--raw-out PATH]\n\
                 Defaults: --n 100 per d --ns 100 --d auto (d=4..=8); initial junction error must be <= 10."
            );
            std::process::exit(0);
        }
        let value = args.next().ok_or_else(|| format!("missing value after {flag}"))?;
        match flag.as_str() {
            "--n" => options.n = value.parse()?,
            "--ns" => options.ns = value.parse()?,
            "--d" => {
                options.fixed_d = if value == "auto" {
                    None
                } else {
                    let d: usize = value.parse()?;
                    if !(4..=8).contains(&d) {
                        return Err("--d must be auto or an integer from 4 through 8".into());
                    }
                    Some(d)
                };
            }
            "--seed" => options.seed = value.parse()?,
            "--raw-out" => options.raw_out = PathBuf::from(value),
            _ => return Err(format!("unknown option {flag}").into()),
        }
    }
    Ok(options)
}

fn search_curve(
    curve: usize,
    d: usize,
    ns: usize,
    rng: &mut Rng,
    samples: &mut Vec<Sample>,
    refusals: &mut usize,
    initial_error_rejections: &mut usize,
) -> bool {
    let mut initial = None;
    for _ in 0..MAX_INITIAL_ATTEMPTS {
        let input = random_input(rng);
        match evaluate(&input, d) {
            Some(evaluation) if evaluation.error <= STOP_ERROR => {
                initial = Some(Candidate { input, evaluation });
                break;
            }
            Some(_) => *initial_error_rejections = initial_error_rejections.saturating_add(1),
            None => *refusals = refusals.saturating_add(1),
        }
    }
    let Some(mut current) = initial else { return false };

    let mut sample_count = 0usize;
    push_sample(samples, curve, sample_count, d, current.input.clone(), current.evaluation.clone());
    sample_count += 1;
    if current.evaluation.error > STOP_ERROR || sample_count >= ns {
        return true;
    }

    let coordinates = ascent_coordinates(d);
    if coordinates.is_empty() {
        return true;
    }
    let mut step_sizes: Vec<f64> = coordinates.iter().map(|coordinate| coordinate_step(&current.input, *coordinate)).collect();
    let mut exhausted = vec![false; coordinates.len()];
    let mut coordinate_index = (rng.next_u64() as usize) % coordinates.len();

    while sample_count < ns {
        let mut searched = 0usize;
        while searched < coordinates.len() && exhausted.get(coordinate_index).copied().unwrap_or(true) {
            coordinate_index = (coordinate_index + 1) % coordinates.len();
            searched += 1;
        }
        if searched == coordinates.len() {
            break;
        }
        let Some(coordinate) = coordinates.get(coordinate_index).copied() else { break };
        let Some(step) = step_sizes.get(coordinate_index).copied() else { break };
        let Some(value) = coordinate_value(&current.input, coordinate) else { break };

        let mut plus = current.input.clone();
        let plus = if set_coordinate(&mut plus, coordinate, value + step) {
            evaluate_candidate(plus, d, curve, sample_count, samples, refusals)
        } else {
            None
        };
        if let Some(candidate) = plus.as_ref() {
            sample_count += 1;
            if candidate.evaluation.error > STOP_ERROR {
                return true;
            }
        }

        let minus = if sample_count < ns {
            let mut trial = current.input.clone();
            if set_coordinate(&mut trial, coordinate, value - step) {
                evaluate_candidate(trial, d, curve, sample_count, samples, refusals)
            } else {
                None
            }
        } else {
            None
        };
        if let Some(candidate) = minus.as_ref() {
            sample_count += 1;
            if candidate.evaluation.error > STOP_ERROR {
                return true;
            }
        }

        let best = match (plus, minus) {
            (Some(a), Some(b)) => {
                let gradient = (a.evaluation.error - b.evaluation.error) / (2.0 * step);
                Some(if gradient >= 0.0 { a } else { b })
            }
            (Some(a), None) => Some(a),
            (None, Some(b)) => Some(b),
            (None, None) => None,
        };
        if let Some(best) = best.filter(|candidate| candidate.evaluation.error > current.evaluation.error) {
            current = best;
            if let Some(step) = step_sizes.get_mut(coordinate_index) {
                *step *= 1.25;
            }
        } else if let Some(step) = step_sizes.get_mut(coordinate_index) {
            let minimum = (coordinate_value(&current.input, coordinate).map_or(0.0, ulp) * 4.0).max(current.input.local_scale * 1e-14);
            *step *= 0.5;
            if *step <= minimum {
                if let Some(done) = exhausted.get_mut(coordinate_index) {
                    *done = true;
                }
            }
        }
        coordinate_index = (coordinate_index + 1) % coordinates.len();
    }
    true
}

fn evaluate_candidate(
    input: SplineInput,
    d: usize,
    curve: usize,
    candidate_index: usize,
    samples: &mut Vec<Sample>,
    refusals: &mut usize,
) -> Option<Candidate> {
    let evaluation = match evaluate(&input, d) {
        Some(evaluation) => evaluation,
        None => {
            *refusals = refusals.saturating_add(1);
            return None;
        }
    };
    push_sample(samples, curve, candidate_index, d, input.clone(), evaluation.clone());
    Some(Candidate { input, evaluation })
}

fn push_sample(samples: &mut Vec<Sample>, curve: usize, candidate: usize, d: usize, input: SplineInput, evaluation: Evaluation) {
    samples.push(Sample { curve, candidate, d, evaluation, input });
}

fn sample_json(sample: &Sample) -> Value {
    json!({
        "curve": sample.curve,
        "candidate": sample.candidate,
        "d": sample.d,
        "junction_error": sample.evaluation.error,
        "junction_order": sample.evaluation.order,
        "points": sample.input.points.iter().map(|point| [point.x, point.y]).collect::<Vec<_>>(),
        "handles": sample.input.handles.iter().map(|row| row.iter().map(|point| [point.x, point.y]).collect::<Vec<_>>()).collect::<Vec<_>>(),
        "intervals": sample.input.intervals,
        "parameters": sample.input.parameters,
        "spans": sample.evaluation.spans.iter().map(|span| span.iter().map(|point| [point.x, point.y]).collect::<Vec<_>>()).collect::<Vec<_>>(),
        "resolved_handles": sample.evaluation.resolved_handles.iter().map(|row| row.iter().map(|point| [point.x, point.y]).collect::<Vec<_>>()).collect::<Vec<_>>()
    })
}

fn random_input(rng: &mut Rng) -> SplineInput {
    let sign_x = if rng.next_u64() & 1 == 0 { 1.0 } else { -1.0 };
    let sign_y = if rng.next_u64() & 1 == 0 { 1.0 } else { -1.0 };
    let origin = Vec2::new(sign_x * rng.range(80_000_000.0, 120_000_000.0), sign_y * rng.range(80_000_000.0, 120_000_000.0));
    let local_scale = rng.range(1.0, 10.0);
    let p0 = origin;
    let p1 = p0 + Vec2::new(rng.range(0.6, 1.8) * local_scale, rng.signed() * local_scale);
    let p2 = p1 + Vec2::new(rng.range(0.6, 1.8) * local_scale, rng.signed() * local_scale);
    let points = vec![p0, p1, p2];
    let h0 = rng.log_range(0.1, 10.0);
    let sampled_h1 = rng.log_range(0.1, 10.0);
    let end_parameter = h0 + sampled_h1;
    let h1 = end_parameter - h0;
    let mut handles = Vec::with_capacity(points.len());
    for point in points.iter().copied() {
        let mut row = Vec::with_capacity(HANDLE_ORDERS);
        for slot in 0..HANDLE_ORDERS {
            let order = slot + 1;
            let denominator = 3.0_f64.powi(order as i32);
            let size = local_scale * rng.range(0.2, 1.2) / denominator;
            row.push(point + Vec2::new(rng.signed() * size, rng.signed() * size));
        }
        handles.push(row);
    }
    SplineInput { points, handles, intervals: [h0, h1], parameters: [0.0, h0, end_parameter], local_scale }
}

fn evaluate(input: &SplineInput, d: usize) -> Option<Evaluation> {
    let h0 = input.intervals[0];
    let h1 = input.intervals[1];
    let (spans, resolved_handles) = fit_point_spline_beziers_with_parameters(&input.points, &input.handles, DEGREE, d, &input.parameters).ok()?;
    if spans.len() != 2 {
        return None;
    }
    let left = spans.first()?;
    let right = spans.get(1)?;
    let mut maximum = 0.0;
    let mut maximum_order = 1;
    for order in 1..=d {
        let a = endpoint_derivative(left, order, true, h0)?;
        let b = endpoint_derivative(right, order, false, h1)?;
        let error = (a - b).x.abs().max((a - b).y.abs());
        if !error.is_finite() {
            return None;
        }
        if error > maximum {
            maximum = error;
            maximum_order = order;
        }
    }
    Some(Evaluation { error: maximum, order: maximum_order, spans, resolved_handles })
}

fn endpoint_derivative(controls: &[Vec2], order: usize, at_end: bool, interval: f64) -> Option<Vec2> {
    let degree = controls.len().checked_sub(1)?;
    if order == 0 || order > degree || !interval.is_finite() || interval <= 0.0 {
        return None;
    }
    let mut differences = controls.to_vec();
    for _ in 0..order {
        let mut next = Vec::with_capacity(differences.len().saturating_sub(1));
        for pair in differences.windows(2) {
            next.push(*pair.get(1)? - *pair.first()?);
        }
        differences = next;
    }
    let delta = if at_end { *differences.last()? } else { *differences.first()? };
    let mut factor = 1.0;
    for offset in 0..order {
        factor *= (degree - offset) as f64;
    }
    let result = delta * (factor / interval.powi(order as i32));
    result.is_finite().then_some(result)
}

fn ascent_coordinates(d: usize) -> Vec<Coordinate> {
    let mut values = Vec::new();
    for index in 0..3 {
        values.push(Coordinate::Point { index, axis: 0 });
        values.push(Coordinate::Point { index, axis: 1 });
    }
    for row in [0, 2] {
        for slot in 0..HANDLE_ORDERS {
            values.push(Coordinate::Handle { row, slot, axis: 0 });
            values.push(Coordinate::Handle { row, slot, axis: 1 });
        }
    }
    let visible_middle = 8usize.saturating_sub(d);
    for slot in 0..visible_middle {
        values.push(Coordinate::Handle { row: 1, slot, axis: 0 });
        values.push(Coordinate::Handle { row: 1, slot, axis: 1 });
    }
    values
}

fn coordinate_value(input: &SplineInput, coordinate: Coordinate) -> Option<f64> {
    let point = match coordinate {
        Coordinate::Point { index, .. } => *input.points.get(index)?,
        Coordinate::Handle { row, slot, .. } => *input.handles.get(row)?.get(slot)?,
    };
    Some(if matches!(coordinate, Coordinate::Point { axis: 0, .. } | Coordinate::Handle { axis: 0, .. }) { point.x } else { point.y })
}

fn set_coordinate(input: &mut SplineInput, coordinate: Coordinate, value: f64) -> bool {
    if !value.is_finite() {
        return false;
    }
    let point = match coordinate {
        Coordinate::Point { index, .. } => input.points.get_mut(index),
        Coordinate::Handle { row, slot, .. } => input.handles.get_mut(row).and_then(|values| values.get_mut(slot)),
    };
    let Some(point) = point else { return false };
    let x_axis = matches!(coordinate, Coordinate::Point { axis: 0, .. } | Coordinate::Handle { axis: 0, .. });
    if x_axis {
        point.x = value;
    } else {
        point.y = value;
    }
    true
}

fn coordinate_step(input: &SplineInput, coordinate: Coordinate) -> f64 {
    let denominator = match coordinate {
        Coordinate::Handle { slot, .. } => 3.0_f64.powi((slot + 1) as i32),
        Coordinate::Point { .. } => 1.0,
    };
    let relative = input.local_scale * 0.02 / denominator;
    relative.max(coordinate_value(input, coordinate).map_or(0.0, ulp) * 32.0)
}

fn ulp(value: f64) -> f64 {
    (next_up(value) - value).abs()
}

fn next_up(value: f64) -> f64 {
    if value.is_nan() || value == f64::INFINITY {
        return value;
    }
    if value == 0.0 {
        return f64::from_bits(1);
    }
    let bits = value.to_bits();
    f64::from_bits(if value > 0.0 { bits + 1 } else { bits - 1 })
}
