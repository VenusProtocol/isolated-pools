import "VTokenCommon.spec";

/*
 * Bad debt: `healBorrow` moves the unpaid part of a debt into `badDebt`, and `badDebtRecovered` (Shortfall) moves
 * it back into cash. `healBorrow` does not accrue; the Comptroller accrues the market before it heals.
 */

/// A heal sets the account's debt to 0 and moves exactly the unpaid part into bad debt: debt before minus the
/// amount received equals the bad debt added. Total borrows fall by the whole debt; nothing is lost or made up.
rule healMovesDebtToBadDebtExactly(env e, address payer, address borrower, uint256 amount) {
    requireOutsideCaller(e);
    mathint debt0 = borrowBalanceStored(borrower);
    mathint borrows0 = totalBorrows();
    mathint bad0 = badDebt();
    mathint cash0 = internalCash();

    healBorrow(e, payer, borrower, amount);

    mathint repaid = internalCash() - cash0;
    assert borrowPrincipalOf(borrower) == 0 && borrowBalanceStored(borrower) == 0;
    assert badDebt() - bad0 == debt0 - repaid;
    assert borrows0 - totalBorrows() == debt0;
    assert amount == 0 => repaid == 0;
}

/// Reachability, one per branch: no repayment, and a partial repayment that leaves bad debt
rule healNoRepaySatisfy(env e, address payer, address borrower) {
    uint256 bad0 = badDebt();
    healBorrow(e, payer, borrower, 0);
    satisfy badDebt() > bad0;
}

rule healPartialRepaySatisfy(env e, address payer, address borrower, uint256 amount) {
    uint256 bad0 = badDebt();
    healBorrow(e, payer, borrower, amount);
    satisfy amount > 0 && badDebt() > bad0;
}

/// Bad debt goes down only when Shortfall reports a recovery, and the tracked cash rises by the same amount
rule badDebtFallsOnlyByShortfall(env e, method f, calldataarg args) filtered {
    f -> !f.isView && f.contract == currentContract
} {
    address shortfall0 = shortfall();
    mathint bad0 = badDebt();
    mathint cash0 = internalCash();
    f(e, args);
    mathint drop = bad0 - badDebt();
    assert drop > 0 => f.selector == sig:badDebtRecovered(uint256).selector && e.msg.sender == shortfall0;
    assert drop > 0 => internalCash() - cash0 == drop;
}

rule badDebtFallsSatisfy(env e, uint256 amount) {
    uint256 bad0 = badDebt();
    badDebtRecovered(e, amount);
    satisfy badDebt() < bad0;
}

/// Bad debt goes up only through `healBorrow`, called by the market's Comptroller
rule badDebtRisesOnlyByHeal(env e, method f, calldataarg args) filtered {
    f -> !f.isView && f.contract == currentContract
} {
    address comptroller0 = comptroller();
    uint256 bad0 = badDebt();
    f(e, args);
    assert badDebt() > bad0 => f.selector == sig:healBorrow(address, address, uint256).selector &&
        e.msg.sender == comptroller0;
}

rule badDebtRisesSatisfy(env e, address payer, address borrower, uint256 amount) {
    uint256 bad0 = badDebt();
    healBorrow(e, payer, borrower, amount);
    satisfy badDebt() > bad0;
}

/// The vToken price counts bad debt at full value: the stored rate is the formula with bad debt included
rule exchangeRateCountsBadDebt() {
    require totalSupply() > 0;
    uint256 rate = exchangeRateStored();
    assert to_mathint(rate) == backingOf() * 10^18 / totalSupply();
}

rule exchangeRateCountsBadDebtSatisfy() {
    require totalSupply() > 0;
    uint256 rate = exchangeRateStored();
    satisfy badDebt() > 0 && rate > 0;
}

/// A heal does not move the vToken price: the debt leaves total borrows and enters bad debt or cash
rule healKeepsExchangeRate(env e, address payer, address borrower, uint256 amount) {
    requireOutsideCaller(e);
    mathint rate0 = rateOf();
    healBorrow(e, payer, borrower, amount);
    assert rateOf() == rate0;
}

rule healKeepsExchangeRateSatisfy(env e, address payer, address borrower, uint256 amount) {
    requireOutsideCaller(e);
    uint256 bad0 = badDebt();
    healBorrow(e, payer, borrower, amount);
    satisfy totalSupply() > 0 && badDebt() > bad0;
}

/// A recovery does not move the vToken price: bad debt turns into cash one for one
rule recoveryKeepsExchangeRate(env e, uint256 amount) {
    mathint rate0 = rateOf();
    badDebtRecovered(e, amount);
    assert rateOf() == rate0;
}

rule recoveryKeepsExchangeRateSatisfy(env e, uint256 amount) {
    badDebtRecovered(e, amount);
    satisfy totalSupply() > 0 && amount > 0;
}
