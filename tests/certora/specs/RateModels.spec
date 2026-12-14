/*
 * Interest rate models (WhitePaper, JumpRateModelV2, TwoKinks): bad debt counts as borrowed in the utilization and
 * so in the borrow rate. The rate curves themselves (slopes, kinks) are not checked here.
 */

methods {
    function utilizationRate(uint256, uint256, uint256, uint256) external returns (uint256) envfree;
    function getBorrowRate(uint256, uint256, uint256, uint256) external returns (uint256) envfree;
}

/// Utilization is (borrows + bad debt) / (cash + borrows + bad debt - reserves), rounded down and capped at 100%,
/// and 0 with no borrows and no bad debt
rule utilizationCountsBadDebt(uint256 cash, uint256 borrows, uint256 reserves, uint256 bad) {
    uint256 u = utilizationRate(cash, borrows, reserves, bad);
    mathint owed = borrows + bad;
    mathint raw = owed == 0 ? 0 : owed * 10^18 / (cash + owed - reserves);
    assert to_mathint(u) == (raw > 10^18 ? 10^18 : raw);
}

rule utilizationCountsBadDebtSatisfy(uint256 cash, uint256 borrows, uint256 reserves, uint256 bad) {
    uint256 u = utilizationRate(cash, borrows, reserves, bad);
    satisfy bad > 0 && u > 0 && to_mathint(u) < 10^18;
}

/// The borrow rate treats bad debt the same as borrows: moving it into borrows leaves the rate unchanged
rule badDebtCountsAsBorrowed(uint256 cash, uint256 borrows, uint256 reserves, uint256 bad) {
    require to_mathint(borrows) + bad <= max_uint256;
    uint256 withBad = getBorrowRate(cash, borrows, reserves, bad);
    uint256 merged = getBorrowRate(cash, require_uint256(borrows + bad), reserves, 0);
    assert withBad == merged;
}

rule badDebtCountsAsBorrowedSatisfy(uint256 cash, uint256 borrows, uint256 reserves, uint256 bad) {
    uint256 withBad = getBorrowRate(cash, borrows, reserves, bad);
    uint256 without = getBorrowRate(cash, borrows, reserves, 0);
    satisfy bad > 0 && withBad > without;
}
