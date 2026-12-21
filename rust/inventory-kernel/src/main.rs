//! Batch protocol: one whitespace-separated stock demand holding shortage row.
use std::io::{self, BufRead, Write};
use inventory_kernel::settle;
use inventory_kernel::replay::{Episode, simulate_parallel, MAX_EPISODES, MAX_PERIODS};

fn run() -> Result<(), String> {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut out = io::BufWriter::new(stdout.lock());
    for (i, line) in stdin.lock().lines().enumerate() {
        let line = line.map_err(|e| e.to_string())?;
        let values: Vec<u64> = line.split_whitespace()
            .map(str::parse::<u64>).collect::<Result<_, _>>()
            .map_err(|e| format!("row {}: {}", i + 1, e))?;
        let [stock, demand, holding, shortage] = values.as_slice() else {
            return Err(format!("row {}: expected four unsigned integers", i + 1));
        };
        let result = settle(*stock, *demand, *holding, *shortage)
            .map_err(|e| format!("row {}: {}", i + 1, e))?;
        writeln!(out, "{} {} {} {}", result.served, result.lost, result.stock, result.cost)
            .map_err(|e| e.to_string())?;
    }
    out.flush().map_err(|e| e.to_string())
}

fn replay(workers: usize) -> Result<(), String> {
    let stdin = io::stdin();
    let mut episodes = Vec::new();
    let mut count = 0usize;
    for (i, line) in stdin.lock().lines().enumerate() {
        let line = line.map_err(|e| e.to_string())?;
        let values: Vec<u64> = line.split_whitespace().map(str::parse::<u64>)
            .collect::<Result<_, _>>().map_err(|e| format!("row {}: {}", i + 1, e))?;
        if values.len() < 10 {
            return Err(format!("row {}: incomplete episode header", i + 1));
        }
        let horizon = usize::try_from(values[9]).map_err(|_| "invalid horizon")?;
        if horizon == 0 || horizon > MAX_PERIODS || values.len() != 10 + 2 * horizon {
            return Err(format!("row {}: incorrect replay period count", i + 1));
        }
        count = count.checked_add(horizon).ok_or("period count overflow")?;
        if count > MAX_PERIODS || episodes.len() >= MAX_EPISODES {
            return Err("batch exceeds supported episode/period limit".into());
        }
        let periods = values[10..].chunks_exact(2).map(|pair| match pair[0] {
            0 => Ok((false, pair[1])),
            1 => Ok((true, pair[1])),
            _ => Err("fill flag must be zero or one"),
        }).collect::<Result<Vec<_>, _>>()?;
        episodes.push(Episode {
            initial_stock: values[0], max_order: values[1], max_demand: values[2],
            lead_time: usize::try_from(values[3]).map_err(|_| "invalid lead time")?,
            holding: values[4], shortage: values[5], unit_order: values[6],
            fixed_order: values[7], target: values[8], periods,
        });
    }
    let results = simulate_parallel(&episodes, workers)?;
    let stdout = io::stdout();
    let mut out = io::BufWriter::new(stdout.lock());
    for e in results {
        writeln!(out, "{} {} {} {} {}", e.cost, e.demand, e.served, e.lost, e.ordered)
            .map_err(|e| e.to_string())?;
    }
    out.flush().map_err(|e| e.to_string())
}

fn dispatch() -> Result<(), String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.as_slice() {
        [] => run(),
        [mode, workers] if mode == "--replay" => {
            replay(workers.parse::<usize>().map_err(|_| "invalid worker count")?)
        }
        _ => Err("usage: inventory-kernel [--replay WORKERS]".into()),
    }
}

fn main() {
    if let Err(error) = dispatch() {
        eprintln!("{error}");
        std::process::exit(1);
    }
}
