//! Full-episode deterministic replay, parallel across independent episodes.
use crate::{settle, LIMIT};
use std::collections::VecDeque;
use std::thread;

pub const MAX_EPISODES: usize = 20_000;
pub const MAX_PERIODS: usize = 2_000_000;

#[derive(Debug, Clone)]
pub struct Episode {
    pub initial_stock: u64,
    pub max_order: u64,
    pub max_demand: u64,
    pub lead_time: usize,
    pub holding: u64,
    pub shortage: u64,
    pub unit_order: u64,
    pub fixed_order: u64,
    pub target: u64,
    pub periods: Vec<(bool, u64)>,
}

#[derive(Debug, PartialEq, Eq)]
pub struct EpisodeResult {
    pub cost: u64,
    pub demand: u64,
    pub served: u64,
    pub lost: u64,
    pub ordered: u64,
}

pub fn simulate(e: &Episode) -> Result<EpisodeResult, &'static str> {
    let horizon = e.periods.len();
    if horizon == 0 || horizon as u64 > LIMIT || e.lead_time == 0
        || e.lead_time > horizon || e.max_order == 0
        || [e.initial_stock, e.max_order, e.max_demand, e.holding,
            e.shortage, e.unit_order, e.fixed_order, e.target]
            .iter().any(|&value| value > LIMIT)
        || e.initial_stock + horizon as u64 * e.max_order > LIMIT
        || e.periods.iter().any(|&(_, demand)| demand > e.max_demand)
    {
        return Err("invalid episode bounds");
    }

    let mut stock = e.initial_stock;
    let mut pipeline = VecDeque::from(vec![0u64; e.lead_time]);
    let mut outstanding = 0;
    let mut result = EpisodeResult { cost: 0, demand: 0, served: 0, lost: 0, ordered: 0 };
    for &(full_fill, demand) in &e.periods {
        // Action uses only the previous settlement and outstanding requests.
        // Receipt and demand are intentionally applied AFTER action selection.
        let action = e.target.saturating_sub(stock + outstanding).min(e.max_order);
        let due = pipeline.pop_front().ok_or("empty pipeline")?;
        outstanding -= due;
        stock += if full_fill { due } else { due / 2 };
        pipeline.push_back(action);
        outstanding += action;

        let settled = settle(stock, demand, e.holding, e.shortage)?;
        stock = settled.stock;
        let order_cost = action * e.unit_order + if action > 0 { e.fixed_order } else { 0 };
        // Config bounds limit total cost to well below u64::MAX.
        result.cost = result.cost.checked_add(settled.cost + order_cost).ok_or("cost overflow")?;
        result.demand += demand;
        result.served += settled.served;
        result.lost += settled.lost;
        result.ordered += action;
    }
    Ok(result)
}

pub fn simulate_parallel(episodes: &[Episode], workers: usize) -> Result<Vec<EpisodeResult>, &'static str> {
    if !(1..=64).contains(&workers) || episodes.is_empty() || episodes.len() > MAX_EPISODES {
        return Err("invalid worker or episode count");
    }
    let total = episodes.iter().try_fold(0usize, |sum, e| sum.checked_add(e.periods.len()))
        .ok_or("period count overflow")?;
    if total > MAX_PERIODS {
        return Err("too many replay periods");
    }

    // Split contiguous chunks and join in submission order. Thread scheduling
    // cannot alter scenario assignment or output order.
    let workers = workers.min(episodes.len());
    let chunk_size = episodes.len().div_ceil(workers);
    thread::scope(|scope| {
        let handles: Vec<_> = episodes.chunks(chunk_size)
            .map(|chunk| scope.spawn(move || chunk.iter().map(simulate).collect::<Result<Vec<_>, _>>()))
            .collect();
        let mut output = Vec::with_capacity(episodes.len());
        for handle in handles {
            output.extend(handle.join().map_err(|_| "replay worker panicked")??);
        }
        Ok(output)
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn episode() -> Episode {
        Episode {
            initial_stock: 0, max_order: 5, max_demand: 3, lead_time: 1,
            holding: 2, shortage: 10, unit_order: 1, fixed_order: 0,
            target: 5, periods: vec![(true, 3), (false, 3), (true, 1)],
        }
    }

    #[test]
    fn delayed_half_fill_and_action_before_receipt() {
        // Orders: 5, 0, 5. Receipts: 0, 2, 0. All five lost units cost 10.
        assert_eq!(simulate(&episode()).unwrap(),
            EpisodeResult { cost: 60, demand: 7, served: 2, lost: 5, ordered: 10 });
    }

    #[test]
    fn stable_order_and_validation() {
        let mut alternate = episode();
        alternate.target = 0;
        let episodes = vec![episode(), alternate, episode()];
        assert_eq!(simulate_parallel(&episodes, 1).unwrap(),
                   simulate_parallel(&episodes, 3).unwrap());
        assert!(simulate_parallel(&episodes, 0).is_err());
        assert!(simulate_parallel(&[], 1).is_err());
        let mut invalid = episode();
        invalid.periods[0].1 = 4;
        assert!(simulate(&invalid).is_err());
    }
}
