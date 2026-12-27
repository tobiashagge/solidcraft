use cad_values::Vec2;
use serde_json::{Value, json};
use solidcraft_geom::bspline::{HPoint, insert_to_multiplicity};
use std::error::Error;
use std::fs;
use std::path::PathBuf;

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let input = option_path(&args, "--input")?;
    let output = option_path(&args, "--output")?;
    let values: Vec<Value> = serde_json::from_slice(&fs::read(input)?)?;
    let mut results = Vec::with_capacity(values.len());
    for value in &values {
        results.push(convert_case(value)?);
    }
    fs::write(output, serde_json::to_vec(&results)?)?;
    println!("converted {} control-point splines to Bezier spans", results.len());
    Ok(())
}

fn option_path(args: &[String], flag: &str) -> Result<PathBuf, Box<dyn Error>> {
    let Some(index) = args.iter().position(|argument| argument == flag) else {
        return Err(format!("missing {flag}").into());
    };
    let Some(value) = args.get(index + 1) else {
        return Err(format!("missing path after {flag}").into());
    };
    Ok(PathBuf::from(value))
}

fn convert_case(value: &Value) -> Result<Value, Box<dyn Error>> {
    let curve = usize_field(value, "curve")?;
    let candidate = usize_field(value, "candidate")?;
    let d = usize_field(value, "d")?;
    if !(4..=8).contains(&d) {
        return Err("continuity must be between four and eight".into());
    }
    let knots = number_array(value.get("knots"), "knots")?;
    let parameters = number_array(value.get("parameters"), "parameters")?;
    if parameters.len() != 3 {
        return Err("control spline needs three fit parameters".into());
    }
    let control_points = vec2_array(value.get("control_points"), "control_points")?;
    let fit_spans = vec2_spans(value.get("fit_spans"), "fit_spans")?;
    if fit_spans.len() != 2 || control_points.len() != 19 - d {
        return Err("control-point span count or spline control count is inconsistent".into());
    }
    let homogeneous: Vec<HPoint> = control_points.iter().map(|point| HPoint { x: point.x, y: point.y, z: 0.0, w: 1.0 }).collect();
    let internal_knot = *parameters.get(1).ok_or("middle parameter is missing")?;
    let (_, bezier_controls) = insert_to_multiplicity(9, &knots, &homogeneous, &[internal_knot], 9)?;
    if bezier_controls.len() != 19 {
        return Err(format!("knot insertion returned {} controls; expected 19", bezier_controls.len()).into());
    }
    let projected: Vec<Vec2> = bezier_controls
        .iter()
        .map(|point| {
            if !point.w.is_finite() || point.w <= 0.0 {
                return Err("control-point conversion produced an invalid weight".into());
            }
            let projected = Vec2::new(point.x / point.w, point.y / point.w);
            if !projected.is_finite() {
                return Err("control-point conversion produced a non-finite point".into());
            }
            Ok(projected)
        })
        .collect::<Result<_, Box<dyn Error>>>()?;
    let first = projected.get(0..=9).ok_or("first Bezier span is incomplete")?.to_vec();
    let second = projected.get(9..=18).ok_or("second Bezier span is incomplete")?.to_vec();
    let control_spans = vec![first, second];
    let intervals = [parameters[1] - parameters[0], parameters[2] - parameters[1]];
    let mut orders = Vec::with_capacity(10);
    for order in 0..=9 {
        let fit_left = endpoint_derivative(&fit_spans[0], order, true, intervals[0])?;
        let fit_right = endpoint_derivative(&fit_spans[1], order, false, intervals[1])?;
        let control_left = endpoint_derivative(&control_spans[0], order, true, intervals[0])?;
        let control_right = endpoint_derivative(&control_spans[1], order, false, intervals[1])?;
        orders.push(json!({
            "order": order,
            "fit_jump": vec2_json(fit_left - fit_right),
            "control_jump": vec2_json(control_left - control_right)
        }));
    }
    Ok(json!({
        "curve": curve,
        "candidate": candidate,
        "d": d,
        "control_points": control_points.iter().map(|point| vec2_json(*point)).collect::<Vec<_>>(),
        "control_spans": control_spans.iter().map(|span| span.iter().map(|point| vec2_json(*point)).collect::<Vec<_>>()).collect::<Vec<_>>(),
        "orders": orders
    }))
}

fn usize_field(value: &Value, field: &str) -> Result<usize, Box<dyn Error>> {
    value
        .get(field)
        .and_then(Value::as_u64)
        .and_then(|number| usize::try_from(number).ok())
        .ok_or_else(|| format!("missing or invalid {field}").into())
}

fn number_array(value: Option<&Value>, field: &str) -> Result<Vec<f64>, Box<dyn Error>> {
    value
        .and_then(Value::as_array)
        .ok_or_else(|| format!("missing {field} array"))?
        .iter()
        .map(|number| number.as_f64().ok_or_else(|| format!("invalid number in {field}").into()))
        .collect()
}

fn vec2_array(value: Option<&Value>, field: &str) -> Result<Vec<Vec2>, Box<dyn Error>> {
    let rows = value.and_then(Value::as_array).ok_or_else(|| format!("missing {field} array"))?;
    rows.iter()
        .map(|row| {
            let components = row.as_array().ok_or_else(|| format!("invalid vector in {field}"))?;
            let x = components.first().and_then(Value::as_f64).ok_or_else(|| format!("missing x in {field}"))?;
            let y = components.get(1).and_then(Value::as_f64).ok_or_else(|| format!("missing y in {field}"))?;
            Ok(Vec2::new(x, y))
        })
        .collect()
}

fn vec2_spans(value: Option<&Value>, field: &str) -> Result<Vec<Vec<Vec2>>, Box<dyn Error>> {
    let rows = value.and_then(Value::as_array).ok_or_else(|| format!("missing {field} array"))?;
    rows.iter()
        .map(|span| {
            let span = span.as_array().ok_or_else(|| format!("invalid span in {field}"))?;
            span.iter()
                .map(|point| {
                    let components = point.as_array().ok_or_else(|| format!("invalid point in {field}"))?;
                    let x = components.first().and_then(Value::as_f64).ok_or_else(|| format!("missing x in {field}"))?;
                    let y = components.get(1).and_then(Value::as_f64).ok_or_else(|| format!("missing y in {field}"))?;
                    Ok(Vec2::new(x, y))
                })
                .collect()
        })
        .collect()
}

fn vec2_json(point: Vec2) -> Value {
    json!([point.x, point.y])
}

fn endpoint_derivative(controls: &[Vec2], order: usize, at_end: bool, interval: f64) -> Result<Vec2, Box<dyn Error>> {
    let degree = controls.len().checked_sub(1).ok_or("empty Bezier controls")?;
    if order > degree {
        return Err("derivative order is too high".into());
    }
    if order == 0 {
        let point = if at_end { *controls.last().ok_or("missing end control")? } else { *controls.first().ok_or("missing start control")? };
        return Ok(point);
    }
    if !interval.is_finite() || interval <= 0.0 {
        return Err("span interval must be finite and positive".into());
    }
    let mut differences = controls.to_vec();
    for _ in 0..order {
        let mut next = Vec::with_capacity(differences.len().saturating_sub(1));
        for pair in differences.windows(2) {
            next.push(*pair.get(1).ok_or("missing difference control")? - *pair.first().ok_or("missing difference control")?);
        }
        differences = next;
    }
    let delta = if at_end { *differences.last().ok_or("missing end difference")? } else { *differences.first().ok_or("missing start difference")? };
    let mut factor = 1.0;
    for offset in 0..order {
        factor *= (degree - offset) as f64;
    }
    let result = delta * (factor / interval.powi(order as i32));
    if !result.is_finite() {
        return Err("computed endpoint derivative is non-finite".into());
    }
    Ok(result)
}
