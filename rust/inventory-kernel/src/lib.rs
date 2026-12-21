//! Integer-cost settlement kernel shared conceptually with the Python simulator.
pub const LIMIT: u64 = 1_000_000;

#[derive(Debug, PartialEq, Eq)]
pub struct Settlement {
    pub served: u64,
    pub lost: u64,
    pub stock: u64,
    pub cost: u64,
}

pub fn settle(stock: u64, demand: u64, holding: u64, shortage: u64)
    -> Result<Settlement, &'static str>
{
    if [stock, demand, holding, shortage].iter().any(|&v| v > LIMIT) {
        return Err("input exceeds supported limit");
    }
    let served = stock.min(demand);
    let lost = demand - served;
    let remaining = stock - served;
    Ok(Settlement { served, lost, stock: remaining,
        cost: remaining * holding + lost * shortage })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shortage() {
        assert_eq!(settle(3, 7, 5, 80).unwrap(),
            Settlement { served: 3, lost: 4, stock: 0, cost: 320 });
    }
    #[test]
    fn surplus() {
        assert_eq!(settle(10, 3, 5, 80).unwrap(),
            Settlement { served: 3, lost: 0, stock: 7, cost: 35 });
    }
    #[test]
    fn boundary_and_rejection() {
        assert_eq!(settle(LIMIT, 0, LIMIT, 0).unwrap().cost, LIMIT * LIMIT);
        assert!(settle(LIMIT + 1, 0, 0, 0).is_err());
    }
}

pub mod replay;
