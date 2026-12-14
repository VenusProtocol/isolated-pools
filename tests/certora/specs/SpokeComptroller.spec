import "ComptrollerHelpers.spec";

/*
 * Rules only the SpokeComptroller has: per market incentive, liquidation and supply allowlists, deviation bounded
 * pricing, `enterMarketForAccount`, the heal and batch liquidation routing, and what a direct hook call can change.
 * The shared Comptroller specs already run on this contract (SpokeComptrollerRisk, Policy, Liquidation,
 * RewardsSettle and SpokePoolMarkets confs) and are not repeated here.
 *
 * Loops run at most twice (`loop_iter` 2): every result holds for accounts with at most two entered markets, two
 * orders per batch liquidation and two reward distributors.
 */

methods {
    function poolIncentive() external returns (uint256) envfree;
    function liquidationIncentiveMantissa() external returns (uint256);
}

definition MIN_POOL_INCENTIVE() returns mathint = 105 * 10^16;

/* ---------- helpers ---------- */

/// Collateral value of `a` in `m` weighted by the collateral factor, at collateral price `p`, as
/// `_accumulateMarketPosition` computes it: each product rounded down
function cfCollateralOf(address m, address a, uint256 p) returns mathint {
    if (!marketListed(m)) {
        return 0;
    }
    mathint vTokenPrice = (vRateG[m] * p) / MANTISSA();
    mathint weighted = (marketCF(m) * vTokenPrice) / MANTISSA();
    return (weighted * vTokensG[m][a]) / MANTISSA();
}

/// Liquidation threshold weighted collateral value at spot
function ltCollateralOf(address m, address a) returns mathint {
    if (!marketListed(m)) {
        return 0;
    }
    mathint vTokenPrice = (vRateG[m] * spotPriceG[m]) / MANTISSA();
    mathint weighted = (marketLT(m) * vTokenPrice) / MANTISSA();
    return (weighted * vTokensG[m][a]) / MANTISSA();
}

/// Debt value of `a` in `m` at price `p`
function debtAt(address m, address a, uint256 p) returns mathint {
    if (!marketListed(m)) {
        return 0;
    }
    return (p * vBorrowsG[m][a]) / MANTISSA();
}

/// Whether every listed market in the account's list had its spot price pushed and its protection state updated
function allAssetsProtected(address a) returns bool {
    uint256 len = assetsLength(a);
    bool r0;
    bool r1;
    if (len > 0 && marketListed(assetAt(a, 0))) {
        r0 = priceUpdatedG[assetAt(a, 0)] && protectionUpdatedG[assetAt(a, 0)];
    } else {
        r0 = true;
    }
    if (len > 1 && marketListed(assetAt(a, 1))) {
        r1 = priceUpdatedG[assetAt(a, 1)] && protectionUpdatedG[assetAt(a, 1)];
    } else {
        r1 = true;
    }
    return r0 && r1;
}

/// Whether no listed market of the account's list had its spot price read before its price was pushed, or its
/// bounded prices read before its protection state was updated, in this call
function noPriceReadBeforeRefresh(address a) returns bool {
    uint256 len = assetsLength(a);
    bool r0;
    bool r1;
    if (len > 0 && marketListed(assetAt(a, 0))) {
        r0 = !spotReadBeforeUpdateG[assetAt(a, 0)] && !boundedReadBeforeProtectionG[assetAt(a, 0)];
    } else {
        r0 = true;
    }
    if (len > 1 && marketListed(assetAt(a, 1))) {
        r1 = !spotReadBeforeUpdateG[assetAt(a, 1)] && !boundedReadBeforeProtectionG[assetAt(a, 1)];
    } else {
        r1 = true;
    }
    return r0 && r1;
}

function requireNothingUpdated(address a) {
    if (assetsLength(a) > 0) {
        require !priceUpdatedG[assetAt(a, 0)] && !protectionUpdatedG[assetAt(a, 0)];
        require !spotReadBeforeUpdateG[assetAt(a, 0)] && !boundedReadBeforeProtectionG[assetAt(a, 0)];
    }
    if (assetsLength(a) > 1) {
        require !priceUpdatedG[assetAt(a, 1)] && !protectionUpdatedG[assetAt(a, 1)];
        require !spotReadBeforeUpdateG[assetAt(a, 1)] && !boundedReadBeforeProtectionG[assetAt(a, 1)];
    }
}

/* ---------- liquidation incentive ---------- */

/// A market with no incentive of its own uses the pool's; the getter a market calls on itself answers for that
/// market, and so does the public per market getter
rule marketIncentiveFallsBackToPool(env e, address m) {
    require e.msg.sender == m;
    uint256 own = liquidationIncentives(m);
    uint256 pool = poolIncentive();
    uint256 forCaller = liquidationIncentiveMantissa(e);
    uint256 effective = effectiveLiquidationIncentive(m);
    assert own == 0 => effective == pool;
    assert own != 0 => effective == own;
    assert forCaller == effective && incentiveFor(m) == effective;
}

rule marketIncentiveOwnSatisfy(env e, address m) {
    require e.msg.sender == m;
    uint256 forCaller = liquidationIncentiveMantissa(e);
    satisfy liquidationIncentives(m) != 0 && forCaller != poolIncentive();
}

rule marketIncentivePoolSatisfy(env e, address m) {
    require e.msg.sender == m;
    uint256 forCaller = liquidationIncentiveMantissa(e);
    satisfy liquidationIncentives(m) == 0 && forCaller == poolIncentive() && forCaller > 0;
}

/// Once a market has its own incentive it never falls back to the pool value: 0 is refused by the setter
rule marketIncentiveNeverUnset(env e, method f, calldataarg args, address m) filtered { f -> !f.isView } {
    require liquidationIncentives(m) != 0;
    f(e, args);
    assert liquidationIncentives(m) != 0;
}

rule marketIncentiveSetSatisfy(env e, address m, uint256 v) {
    uint256 before = liquidationIncentives(m);
    setMarketLiquidationIncentive(e, m, v);
    satisfy before != 0 && liquidationIncentives(m) == v && v != before;
}

/// Once set, the pool incentive is at least 105%, the floor a market at the default 5% protocol cut needs
invariant poolIncentiveAtLeastFloor()
    poolIncentive() == 0 || to_mathint(poolIncentive()) >= MIN_POOL_INCENTIVE();

rule poolIncentiveSetSatisfy(env e, uint256 v) {
    setLiquidationIncentive(e, v);
    satisfy to_mathint(poolIncentive()) == MIN_POOL_INCENTIVE();
}

/// A market's own incentive covers 100% plus its protocol cut, so the liquidator never gets less than it repaid.
/// The cut changes only in the market (`VToken.setProtocolSeizeShare`), which checks the same bound.
invariant marketIncentiveCoversSeizeShare(address m)
    liquidationIncentives(m) != 0 => to_mathint(liquidationIncentives(m)) >= MANTISSA() + vSeizeShareG[m];

/// A market with its own incentive keeps liquidation threshold x incentive under 100%, so liquidating it lowers the
/// shortfall. Both setters check the product (`SpokeComptroller.sol:926`, `:1253`).
invariant marketIncentiveParamsSafe(address m)
    liquidationIncentives(m) != 0 => marketLT(m) * liquidationIncentives(m) < MANTISSA() * MANTISSA();

rule marketIncentiveParamsSafeSatisfy(env e, address m, uint256 v) {
    setMarketLiquidationIncentive(e, m, v);
    satisfy marketLT(m) > 0 && to_mathint(marketLT(m) * v) > MANTISSA() * MANTISSA() / 2;
}

/// A market on the pool incentive is covered only while its cut stays within the pool floor: lowering the pool
/// value does not recheck the markets that fall back to it
rule poolIncentiveBelowMarketCutSatisfy(env e, address m, uint256 v) {
    require marketListed(m) && liquidationIncentives(m) == 0;
    require to_mathint(vSeizeShareG[m]) == 10^17;
    setLiquidationIncentive(e, v);
    satisfy to_mathint(incentiveFor(m)) < MANTISSA() + vSeizeShareG[m];
}

/// The liquidator gets vTokens worth at least what it repaid, give or take one vToken, when the collateral
/// market's incentive covers 100% plus its cut (`marketIncentiveCoversSeizeShare`, or a pool-incentive market whose
/// cut is within the pool floor). The seize amount and the cut are the contract's own formulas.
rule liquidatorGetsAtLeastRepaid(env e, address borrowed, address collateral, address liquidator, address borrower, uint256 repay) {
    require to_mathint(incentiveFor(collateral)) >= MANTISSA() + vSeizeShareG[collateral];
    require liquidator != borrower;
    uint256 err;
    uint256 tokens;
    err, tokens = liquidateCalculateSeizeTokens(e, borrowed, collateral, repay);
    uint256 liq0 = vTokensG[collateral][liquidator];
    seizeCVL(collateral, borrowed, liquidator, borrower, tokens);
    mathint received = vTokensG[collateral][liquidator] - liq0;
    assert (received + 1) * vRateG[collateral] * spotPriceG[collateral] >= repay * spotPriceG[borrowed] * MANTISSA();
}

rule liquidatorGetsAtLeastRepaidSatisfy(env e, address borrowed, address collateral, address liquidator, address borrower, uint256 repay) {
    require liquidator != borrower && borrowed != collateral;
    uint256 err;
    uint256 tokens;
    err, tokens = liquidateCalculateSeizeTokens(e, borrowed, collateral, repay);
    uint256 liq0 = vTokensG[collateral][liquidator];
    seizeCVL(collateral, borrowed, liquidator, borrower, tokens);
    satisfy vTokensG[collateral][liquidator] > liq0 && vSeizeShareG[collateral] > 0;
}

/* ---------- allowlists ---------- */

/// With the liquidation allowlist on, only an allowed account receives seized collateral
rule seizeRespectsLiquidationAllowlist(env e, address collateral, address seizer, address liquidator, address borrower) {
    bool listOn = isLiquidationAllowlistEnabled();
    bool allowed = isAllowedLiquidator(liquidator);
    preSeizeHook(e, collateral, seizer, liquidator, borrower);
    assert listOn => allowed;
}

rule seizeRespectsLiquidationAllowlistSatisfy(env e, address collateral, address seizer, address liquidator, address borrower) {
    bool listOn = isLiquidationAllowlistEnabled();
    preSeizeHook(e, collateral, seizer, liquidator, borrower);
    satisfy listOn;
}

/// With the liquidation allowlist on, only an allowed caller heals, including a borrower holding no vTokens,
/// whose heal reaches no seize
rule healRespectsLiquidationAllowlist(env e, address u) {
    bool listOn = isLiquidationAllowlistEnabled();
    bool allowed = isAllowedLiquidator(e.msg.sender);
    healAccount(e, u);
    assert listOn => allowed;
}

rule healRespectsLiquidationAllowlistSatisfy(env e, address u) {
    require assetsLength(u) == 1;
    bool listOn = isLiquidationAllowlistEnabled();
    healAccount(e, u);
    satisfy listOn && vTokensG[assetAt(u, 0)][u] == 0;
}

/// With the liquidation allowlist on, only an allowed caller runs a batch liquidation. It has no entry check: a
/// successful one clears a nonzero debt, so at least one order ran and seized through `preSeizeHook`.
rule liquidateAccountRespectsLiquidationAllowlist(env e, address b, SpokeComptrollerStorage.LiquidationOrder[] orders) {
    require assetsLength(b) <= 2 && orders.length <= 2; // loop bound
    bool listOn = isLiquidationAllowlistEnabled();
    bool allowed = isAllowedLiquidator(e.msg.sender);
    liquidateAccount(e, b, orders);
    assert listOn => allowed;
}

rule liquidateAccountRespectsLiquidationAllowlistSatisfy(env e, address b, SpokeComptrollerStorage.LiquidationOrder[] orders) {
    require orders.length <= 2;
    bool listOn = isLiquidationAllowlistEnabled();
    liquidateAccount(e, b, orders);
    satisfy listOn;
}

/// The supply allowlist meters minting only: a transfer can still give vTokens to an account not on it
rule transferToNonAllowedSupplierSatisfy(env e, address vToken, address src, address dst, uint256 tokens) {
    bool listOn = isSupplyAllowlistEnabled(vToken);
    bool allowed = isAllowedSupplier(vToken, dst);
    preTransferHook(e, vToken, src, dst, tokens);
    satisfy listOn && !allowed && tokens > 0;
}

/* ---------- heal or batch liquidation ---------- */

/// A small account in shortfall is served by heal when its clearable debt (each market's collateral divided by its
/// own incentive) is at most its debt, and by `liquidateAccount` when it is above. The two conditions are disjoint,
/// so from one state at most one of the two succeeds.
rule healOnlyWhenCollateralShort(env e, address u) {
    require assetsLength(u) <= 2; // loop bound
    mathint debt = totalDebtCVL(u);
    mathint clearable = totalClearableCVL(u);
    healAccount(e, u);
    assert clearable <= debt;
}

rule liquidateAccountOnlyWhenCollateralClears(env e, address u, SpokeComptrollerStorage.LiquidationOrder[] orders) {
    require assetsLength(u) <= 2 && orders.length <= 2; // loop bound
    mathint debt = totalDebtCVL(u);
    mathint clearable = totalClearableCVL(u);
    liquidateAccount(e, u, orders);
    assert debt < clearable;
}

/// Pure arithmetic: debt below the clearable debt means debt x lowest incentive < collateral value, the
/// `liquidateAccountOnlyWhenCollateralCovers` statement (ComptrollerLiquidation.spec) on this pool. With
/// `liquidateAccountOnlyWhenCollateralClears` it follows for every batch liquidation.
/// Per list entry k: `listedK` (entered and listed), collateral value `collK` (`spotCollateralOf`), incentive
/// `incentiveK`; clearable and lowest incentive as `clearableOf` and `minIncentiveCVL` compute them.
rule collateralCoversFromClearable(uint256 coll0, uint256 coll1, uint256 incentive0, uint256 incentive1,
    bool listed0, bool listed1, uint256 debt) {
    mathint clear0 = listed0 && incentive0 != 0 ? (coll0 * MANTISSA()) / incentive0 : 0;
    mathint clear1 = listed1 && incentive1 != 0 ? (coll1 * MANTISSA()) / incentive1 : 0;
    mathint coll = (listed0 ? coll0 : 0) + (listed1 ? coll1 : 0);
    mathint i0 = listed0 ? incentive0 : max_uint256;
    mathint i1 = listed1 ? incentive1 : max_uint256;
    mathint minIncentive = i0 < i1 ? i0 : i1;
    require to_mathint(debt) < clear0 + clear1;
    assert debt * minIncentive < coll * MANTISSA();
}

rule collateralCoversFromClearableSatisfy(uint256 coll0, uint256 coll1, uint256 incentive0, uint256 incentive1,
    uint256 debt) {
    require incentive0 != incentive1 && debt > 0;
    mathint clear0 = incentive0 != 0 ? (coll0 * MANTISSA()) / incentive0 : 0;
    mathint clear1 = incentive1 != 0 ? (coll1 * MANTISSA()) / incentive1 : 0;
    satisfy to_mathint(debt) < clear0 + clear1;
}

/// For a one market account, the healer gets collateral worth at most what it repaid x incentive, give or take one
/// unit of value. `healRepaymentExact` proves the heal repays ceil(balance x clearable / debt); this rule proves that
/// repayment is enough, with every value computed as `spotCollateralOf`, `clearableOf` and `spotDebtOf` do.
/// The heal reverts unless debt > 0 and clearable <= debt (`healRepaymentExact`, `healOnlyWhenCollateralShort`).
/// A nonzero vToken balance makes the heal divide by the incentive, so it is nonzero there and at least 1e18
/// (`incentiveAtLeastOne` in ComptrollerRisk.spec).
rule healValueBound(uint256 rate, uint256 price, uint256 tokens, uint256 balance, uint256 incentive) {
    require tokens == 0 || to_mathint(incentive) >= MANTISSA();
    mathint value = (((rate * price) / MANTISSA()) * tokens) / MANTISSA();
    mathint clearable;
    if (tokens == 0) { clearable = 0; } else { clearable = (value * MANTISSA()) / incentive; }
    mathint debt = (price * balance) / MANTISSA();
    require debt > 0 && clearable <= debt;
    mathint repaid = (balance * clearable + debt - 1) / debt;
    // Steps of the proof, each one used by the next
    assert repaid * debt >= balance * clearable;
    assert price * balance >= debt * MANTISSA();
    assert price * repaid >= clearable * MANTISSA();
    assert tokens != 0 => incentive * clearable + incentive > value * MANTISSA();
    assert value * MANTISSA() * MANTISSA() <= incentive * (price * repaid + MANTISSA());
}

rule healValueBoundSatisfy(uint256 rate, uint256 price, uint256 tokens, uint256 balance, uint256 incentive) {
    require to_mathint(incentive) >= MANTISSA() && tokens > 0;
    mathint value = (((rate * price) / MANTISSA()) * tokens) / MANTISSA();
    mathint clearable = (value * MANTISSA()) / incentive;
    mathint debt = (price * balance) / MANTISSA();
    require debt > 0 && clearable <= debt;
    mathint repaid = (balance * clearable + debt - 1) / debt;
    satisfy repaid > 0 && value * MANTISSA() * MANTISSA() > incentive * price * repaid;
}

/// Pure arithmetic, two markets each with its own incentive: the healer gets collateral worth at most what it repaid
/// x the larger incentive, give or take one unit of value per market. Per market k: collateral value `valueK`
/// (`spotCollateralOf`), incentive `incentiveK`, clearable `clearK` (`clearableOf`), spot price `priceK`, borrow
/// balance `balanceK`, debt value `debtK` (`spotDebtOf`), repayment `repaidK` (`healRepaymentExact`). Same
/// assumptions as `healValueBound`: debt > 0, clearable <= debt, and an incentive of at least 1e18 where value is held.
rule healValueBoundTwoMarkets(uint256 value0, uint256 value1, uint256 incentive0, uint256 incentive1,
    uint256 price0, uint256 price1, uint256 balance0, uint256 balance1) {
    require value0 == 0 || to_mathint(incentive0) >= MANTISSA();
    require value1 == 0 || to_mathint(incentive1) >= MANTISSA();
    mathint clear0;
    mathint clear1;
    if (value0 == 0) { clear0 = 0; } else { clear0 = (value0 * MANTISSA()) / incentive0; }
    if (value1 == 0) { clear1 = 0; } else { clear1 = (value1 * MANTISSA()) / incentive1; }
    mathint clearable = clear0 + clear1;
    mathint debt0 = (price0 * balance0) / MANTISSA();
    mathint debt1 = (price1 * balance1) / MANTISSA();
    mathint debt = debt0 + debt1;
    require debt > 0 && clearable <= debt;
    mathint repaid0 = (balance0 * clearable + debt - 1) / debt;
    mathint repaid1 = (balance1 * clearable + debt - 1) / debt;
    mathint maxIncentive = incentive0 > incentive1 ? incentive0 : incentive1;
    // Steps of the proof, each one used by the next.
    // Seized value is at most each incentive x its clearable, plus one unit per market.
    assert value0 != 0 => incentive0 * clear0 + incentive0 > value0 * MANTISSA();
    assert value1 != 0 => incentive1 * clear1 + incentive1 > value1 * MANTISSA();
    assert (value0 + value1) * MANTISSA() <= maxIncentive * (clearable + 2);
    // Repaid value is at least the clearable debt.
    assert repaid0 * debt >= balance0 * clearable && repaid1 * debt >= balance1 * clearable;
    assert price0 * balance0 >= debt0 * MANTISSA() && price1 * balance1 >= debt1 * MANTISSA();
    assert price0 * repaid0 * debt >= debt0 * clearable * MANTISSA();
    assert price1 * repaid1 * debt >= debt1 * clearable * MANTISSA();
    assert (price0 * repaid0 + price1 * repaid1) * debt >= debt * clearable * MANTISSA();
    assert price0 * repaid0 + price1 * repaid1 >= clearable * MANTISSA();
    // Together.
    assert (value0 + value1) * MANTISSA() * MANTISSA() <= maxIncentive * (clearable * MANTISSA() + 2 * MANTISSA());
    assert (value0 + value1) * MANTISSA() * MANTISSA() <=
        maxIncentive * (price0 * repaid0 + price1 * repaid1 + 2 * MANTISSA());
}

rule healValueBoundTwoMarketsSatisfy(uint256 value0, uint256 value1, uint256 incentive0, uint256 incentive1,
    uint256 price0, uint256 price1, uint256 balance0, uint256 balance1) {
    require to_mathint(incentive0) >= MANTISSA() && to_mathint(incentive1) >= MANTISSA() && incentive0 != incentive1;
    mathint clearable = (value0 * MANTISSA()) / incentive0 + (value1 * MANTISSA()) / incentive1;
    mathint debt = (price0 * balance0) / MANTISSA() + (price1 * balance1) / MANTISSA();
    require debt > 0 && clearable <= debt;
    mathint repaid0 = (balance0 * clearable + debt - 1) / debt;
    mathint repaid1 = (balance1 * clearable + debt - 1) / debt;
    satisfy value0 > 0 && value1 > 0 && repaid0 > 0 && repaid1 > 0;
}

rule healRouteSatisfy(env e, address u) {
    require assetsLength(u) == 1;
    mathint clearable = totalClearableCVL(u);
    healAccount(e, u);
    satisfy clearable > 0;
}

rule liquidateAccountRouteSatisfy(env e, address u, SpokeComptrollerStorage.LiquidationOrder[] orders) {
    require assetsLength(u) == 1 && orders.length == 1;
    liquidateAccount(e, u, orders);
    satisfy true;
}

/// Each heal repayment, in either market of the account's list, is exactly the borrow's share of the clearable debt,
/// rounded up once, and the rest of the borrow becomes bad debt
rule healRepaymentExact(env e, address u, address m) {
    requireDistinctAssets(u);
    require inAssets(u, m) && marketListed(m);
    mathint debt = totalDebtCVL(u);
    mathint clearable = totalClearableCVL(u);
    uint256 balance = vBorrowsG[m][u];
    uint256 bad0 = vBadDebtG[m];
    mathint repaid0 = healRepaidG[m][u];
    healAccount(e, u);
    mathint repaid = healRepaidG[m][u] - repaid0;
    assert debt > 0;
    assert repaid == (balance * clearable + debt - 1) / debt;
    assert to_mathint(vBadDebtG[m]) == bad0 + balance - repaid;
    assert vBorrowsG[m][u] == 0;
}

rule healRepaymentExactSatisfy(env e, address u, address m) {
    requireDistinctAssets(u);
    require assetsLength(u) == 2 && assetAt(u, 1) == m;
    uint256 bad0 = vBadDebtG[m];
    mathint repaid0 = healRepaidG[m][u];
    healAccount(e, u);
    satisfy healRepaidG[m][u] - repaid0 > 0 && vBadDebtG[m] > bad0;
}

/// A heal is blocked while repayments are paused in a market where it repays a nonzero amount (the account owes it
/// and some collateral can be cleared)
rule healBlockedWhenRepayPaused(env e, address u, address m) {
    require assetsLength(u) <= 2; // loop bound
    require assetsLength(u) >= 1 && assetAt(u, 0) == m && marketListed(m);
    require vBorrowsG[m][u] > 0 && totalClearableCVL(u) > 0;
    require actionPausedFlag(m, REPAY());
    healAccount@withrevert(e, u);
    assert lastReverted;
}

rule healBlockedWhenRepayPausedSatisfy(env e, address u, address m) {
    require assetsLength(u) == 1 && assetAt(u, 0) == m && marketListed(m);
    require vBorrowsG[m][u] > 0 && totalClearableCVL(u) > 0;
    healAccount@withrevert(e, u);
    satisfy !lastReverted;
}

/// Only a heal raises a market's bad debt
rule onlyHealRaisesBadDebt(env e, method f, calldataarg args, address m) filtered { f -> !f.isView } {
    uint256 bad0 = vBadDebtG[m];
    f(e, args);
    assert vBadDebtG[m] > bad0 => f.selector == sig:healAccount(address).selector;
}

/* ---------- deviation bounded pricing ---------- */

/// Borrowing power values collateral and debt at the deviation bounded oracle's prices, weighted by the collateral
/// factor; the liquidation check values both at spot, weighted by the liquidation threshold. Exact, per market
/// rounding as in `_accumulateMarketPosition`.
rule healthChecksUseTheirPrices(address a) {
    require assetsLength(a) <= 2; // loop bound
    uint256 len = assetsLength(a);
    mathint cf0; mathint bd0; mathint lt0; mathint sd0;
    mathint cf1; mathint bd1; mathint lt1; mathint sd1;
    // Each entry is read only when the list has it: an out of range read reverts and would drop the path
    if (len > 0) {
        address m0 = assetAt(a, 0);
        cf0 = cfCollateralOf(m0, a, boundedCollateralPriceG[m0]);
        bd0 = debtAt(m0, a, boundedDebtPriceG[m0]);
        lt0 = ltCollateralOf(m0, a);
        sd0 = debtAt(m0, a, spotPriceG[m0]);
    } else {
        cf0 = 0; bd0 = 0; lt0 = 0; sd0 = 0;
    }
    if (len > 1) {
        address m1 = assetAt(a, 1);
        cf1 = cfCollateralOf(m1, a, boundedCollateralPriceG[m1]);
        bd1 = debtAt(m1, a, boundedDebtPriceG[m1]);
        lt1 = ltCollateralOf(m1, a);
        sd1 = debtAt(m1, a, spotPriceG[m1]);
    } else {
        cf1 = 0; bd1 = 0; lt1 = 0; sd1 = 0;
    }

    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(a);
    mathint coll = cf0 + cf1;
    mathint debt = bd0 + bd1;
    assert coll > debt => to_mathint(liquidity) == coll - debt && shortfall == 0;
    assert coll <= debt => liquidity == 0 && to_mathint(shortfall) == debt - coll;

    uint256 err1; uint256 liquidity1; uint256 shortfall1;
    err1, liquidity1, shortfall1 = getAccountLiquidity(a);
    mathint collSpot = lt0 + lt1;
    mathint debtSpot = sd0 + sd1;
    assert collSpot > debtSpot => to_mathint(liquidity1) == collSpot - debtSpot && shortfall1 == 0;
    assert collSpot <= debtSpot => liquidity1 == 0 && to_mathint(shortfall1) == debtSpot - collSpot;
}

rule healthChecksUseTheirPricesSatisfy(address a) {
    require assetsLength(a) == 1;
    address m = assetAt(a, 0);
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(a);
    satisfy liquidity > 0 && boundedCollateralPriceG[m] < spotPriceG[m];
}

/// Borrowing power is never better than at spot, provided the deviation bounded oracle never values collateral
/// above spot or debt below spot (the oracle's contract, not proved here)
rule borrowingPowerNoBetterThanSpot(address a) {
    require assetsLength(a) <= 2; // loop bound
    uint256 len = assetsLength(a);
    mathint c0; mathint d0;
    mathint c1; mathint d1;
    // Each entry is read only when the list has it, as in `healthChecksUseTheirPrices`
    if (len > 0) {
        address m0 = assetAt(a, 0);
        require boundedCollateralPriceG[m0] <= spotPriceG[m0] && boundedDebtPriceG[m0] >= spotPriceG[m0];
        c0 = cfCollateralOf(m0, a, spotPriceG[m0]);
        d0 = debtAt(m0, a, spotPriceG[m0]);
    } else {
        c0 = 0; d0 = 0;
    }
    if (len > 1) {
        address m1 = assetAt(a, 1);
        require boundedCollateralPriceG[m1] <= spotPriceG[m1] && boundedDebtPriceG[m1] >= spotPriceG[m1];
        c1 = cfCollateralOf(m1, a, spotPriceG[m1]);
        d1 = debtAt(m1, a, spotPriceG[m1]);
    } else {
        c1 = 0; d1 = 0;
    }
    mathint spotLiquidity = c0 + c1 > d0 + d1 ? c0 + c1 - d0 - d1 : 0;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(a);
    assert to_mathint(liquidity) <= spotLiquidity;
}

rule borrowingPowerNoBetterThanSpotSatisfy(address a) {
    require assetsLength(a) == 1;
    address m = assetAt(a, 0);
    require boundedCollateralPriceG[m] < spotPriceG[m] && boundedDebtPriceG[m] > spotPriceG[m];
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(a);
    satisfy liquidity > 0;
}

/// Pure arithmetic, per market: with collateral factor <= liquidation threshold and bounded collateral price <= spot
/// <= bounded debt price, the borrow check's collateral term (`cfCollateralOf`) is at most the liquidation check's
/// (`ltCollateralOf`) and its debt term (`debtAt`) at least the liquidation check's. With
/// `healthChecksUseTheirPrices`, summed over the list: no borrowing shortfall means collateral >= debt on the borrow
/// check, so collateral >= debt at spot too, and no liquidation shortfall (`borrowCheckStricterTwoMarkets` in
/// ComptrollerPolicy.spec on this pool). Same assumptions as there: `collateralFactorBounded`, and the oracle bound.
rule borrowWeightsWithinLiquidationWeights(uint256 rate, uint256 cf, uint256 lt, uint256 boundedCollateralPrice,
    uint256 spot, uint256 boundedDebtPrice, uint256 tokens, uint256 borrows) {
    require cf <= lt;
    require boundedCollateralPrice <= spot && spot <= boundedDebtPrice;
    mathint priceLow = (rate * boundedCollateralPrice) / MANTISSA();
    mathint priceSpot = (rate * spot) / MANTISSA();
    mathint weightedLow = (cf * priceLow) / MANTISSA();
    mathint weightedSpot = (lt * priceSpot) / MANTISSA();
    assert priceLow <= priceSpot;
    assert weightedLow <= weightedSpot;
    assert (weightedLow * tokens) / MANTISSA() <= (weightedSpot * tokens) / MANTISSA();
    assert (boundedDebtPrice * borrows) / MANTISSA() >= (spot * borrows) / MANTISSA();
}

rule borrowWeightsWithinLiquidationWeightsSatisfy(uint256 rate, uint256 cf, uint256 lt, uint256 boundedCollateralPrice,
    uint256 spot, uint256 tokens) {
    require cf < lt && boundedCollateralPrice < spot;
    mathint weightedLow = (cf * ((rate * boundedCollateralPrice) / MANTISSA())) / MANTISSA();
    mathint weightedSpot = (lt * ((rate * spot) / MANTISSA())) / MANTISSA();
    satisfy (weightedLow * tokens) / MANTISSA() < (weightedSpot * tokens) / MANTISSA();
}

/// A borrow pushes the spot price and updates the protection state of every market the borrower is in, before it
/// reads any spot or bounded price of those markets
rule borrowRefreshesProtection(env e, address vToken, address borrower, uint256 amount) {
    // Loop bound: up to 2 entries after the call, counting the market the hook may enter
    require assetsLength(borrower) <= 1 || (assetsLength(borrower) == 2 && membership(vToken, borrower));
    requireNothingUpdated(borrower);
    // Nothing is refreshed or read yet at the start of the call, including in the market the hook may enter
    require !priceUpdatedG[vToken] && !protectionUpdatedG[vToken];
    require !spotReadBeforeUpdateG[vToken] && !boundedReadBeforeProtectionG[vToken];
    preBorrowHook(e, vToken, borrower, amount);
    assert allAssetsProtected(borrower);
    assert noPriceReadBeforeRefresh(borrower);
}

rule borrowRefreshesProtectionSatisfy(env e, address vToken, address borrower, uint256 amount) {
    require assetsLength(borrower) == 1;
    preBorrowHook(e, vToken, borrower, amount);
    satisfy assetAt(borrower, 0) != vToken && amount > 0;
}

rule borrowRefreshesProtectionTwoMarketsSatisfy(env e, address vToken, address borrower, uint256 amount) {
    require assetsLength(borrower) == 2 && membership(vToken, borrower);
    preBorrowHook(e, vToken, borrower, amount);
    satisfy amount > 0;
}

/// A redeem of a nonzero amount from an entered market does the same for the redeemer. Transfers run the same check.
/// No redeem reads a spot or bounded price of the redeemer's markets before refreshing it.
rule redeemRefreshesProtection(env e, address vToken, address redeemer, uint256 tokens) {
    require assetsLength(redeemer) <= 2; // loop bound
    requireNothingUpdated(redeemer);
    bool member = membership(vToken, redeemer);
    preRedeemHook(e, vToken, redeemer, tokens);
    assert member && tokens > 0 => allAssetsProtected(redeemer);
    assert noPriceReadBeforeRefresh(redeemer);
}

rule redeemRefreshesProtectionSatisfy(env e, address vToken, address redeemer, uint256 tokens) {
    bool member = membership(vToken, redeemer);
    preRedeemHook(e, vToken, redeemer, tokens);
    satisfy member && tokens > 0;
}

/// The read records fire: the two liquidity views, run with nothing refreshed, record a snapshot read before accrual,
/// a spot read before the price push and a bounded read before the protection update
rule readBeforeRefreshRecordedSatisfy(address a) {
    require assetsLength(a) == 1;
    address m = assetAt(a, 0);
    require !accruedG[m] && !priceUpdatedG[m] && !protectionUpdatedG[m];
    require !snapshotReadBeforeAccrueG[m] && !spotReadBeforeUpdateG[m] && !boundedReadBeforeProtectionG[m];
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(a);
    uint256 err1; uint256 liquidity1; uint256 shortfall1;
    err1, liquidity1, shortfall1 = getBorrowingPower(a);
    satisfy snapshotReadBeforeAccrueG[m] && spotReadBeforeUpdateG[m] && boundedReadBeforeProtectionG[m];
}

/* ---------- direct hook calls ---------- */

definition isPolicyHook(method f) returns bool =
    f.selector == sig:preMintHook(address, address, uint256).selector ||
    f.selector == sig:preRedeemHook(address, address, uint256).selector ||
    f.selector == sig:preRepayHook(address, address).selector ||
    f.selector == sig:preLiquidateHook(address, address, address, uint256, bool).selector ||
    f.selector == sig:preSeizeHook(address, address, address, address).selector ||
    f.selector == sig:preTransferHook(address, address, address, uint256).selector ||
    f.selector == sig:mintVerify(address, address, uint256, uint256).selector ||
    f.selector == sig:redeemVerify(address, address, uint256, uint256).selector ||
    f.selector == sig:borrowVerify(address, address, uint256).selector ||
    f.selector == sig:repayBorrowVerify(address, address, address, uint256, uint256).selector ||
    f.selector == sig:liquidateBorrowVerify(address, address, address, address, uint256, uint256).selector ||
    f.selector == sig:seizeVerify(address, address, address, address, uint256).selector ||
    f.selector == sig:transferVerify(address, address, address, uint256).selector ||
    f.selector == sig:updatePrices(address).selector;

/// A hook changes no Comptroller storage, whoever calls it: no membership, no setting, no funds (the Comptroller
/// holds none). Price and reward updates go to other contracts.
rule hooksChangeNoStorage(env e, method f, calldataarg args) filtered { f -> isPolicyHook(f) } {
    storage before = lastStorage;
    f(e, args);
    assert lastStorage[currentContract] == before[currentContract];
}

rule hooksChangeNoStorageSatisfy(env e, method f, calldataarg args) filtered { f -> isPolicyHook(f) } {
    f(e, args);
    satisfy true;
}

/// The borrow hook called by anyone but the market itself changes no storage either; only the market can enter a
/// borrower (`borrowLeavesNoShortfall`)
rule borrowHookDirectCallChangesNoStorage(env e, address vToken, address borrower, uint256 amount) {
    require e.msg.sender != vToken;
    storage before = lastStorage;
    preBorrowHook(e, vToken, borrower, amount);
    assert lastStorage[currentContract] == before[currentContract];
}

rule borrowHookDirectCallSatisfy(env e, address vToken, address borrower, uint256 amount) {
    require e.msg.sender != vToken;
    preBorrowHook(e, vToken, borrower, amount);
    satisfy amount > 0;
}

/* ---------- enterMarketForAccount ---------- */

/// Entering for another account needs a nonzero account and a listed, unpaused market, and changes that one
/// membership only
rule enterMarketForAccountEffects(env e, address account, address v, address otherAccount, address otherMarket) {
    require otherAccount != account || otherMarket != v;
    bool other0 = membership(otherMarket, otherAccount);
    bool paused = actionPausedFlag(v, ENTER_MARKET());
    enterMarketForAccount(e, account, v);
    assert account != 0 && marketListed(v) && !paused;
    assert membership(v, account);
    assert membership(otherMarket, otherAccount) == other0;
}

rule enterMarketForAccountSatisfy(env e, address account, address v) {
    bool before = membership(v, account);
    enterMarketForAccount(e, account, v);
    satisfy !before && account != e.msg.sender;
}

/* ---------- removing a market ---------- */

rule unlistWithOpenDebtSatisfy(env e, address m, address a) {
    require membership(m, a) && vBorrowsG[m][a] > 0 && vTotalBorrowsG[m] > 0;
    unlistMarket(e, m);
    satisfy !marketListed(m);
}
