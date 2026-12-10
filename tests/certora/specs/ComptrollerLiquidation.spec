import "ComptrollerHelpers.spec";

/*
 * Liquidation, heal, batch liquidation and seize math of the pool Comptroller. Runs unchanged on the plain
 * Comptroller and on the SpokeComptroller.
 *
 * `healAccount` and `liquidateAccount` loop over the account's markets and the orders: every result here holds for
 * accounts with at most two entered markets and at most two orders (`loop_iter` 2).
 * A normal liquidation is `VToken.liquidateBorrow`; the setup's `forceLiquidateCVL` runs the same steps (accrue,
 * `preLiquidateHook`, repay, seize with this Comptroller's seize amount), so it is used with `skip = false` for it.
 * Where two entries of an account's list are read, they are distinct: `membershipMatchesAssets`
 * (ComptrollerPolicy.spec) proves the list has no duplicates.
 */

/// The account's first two list entries are distinct, as `membershipMatchesAssets` (ComptrollerPolicy.spec) proves
function requireDistinctAssets(address a) {
    require assetsLength(a) <= 2;
    if (assetsLength(a) == 2) {
        require assetAt(a, 0) != assetAt(a, 1);
    }
}

/// Lowest incentive over the account's listed markets (max_uint256 if it has none)
function minIncentiveCVL(address a) returns mathint {
    uint256 len = assetsLength(a);
    mathint i0;
    mathint i1;
    if (len > 0 && marketListed(assetAt(a, 0))) { i0 = incentiveFor(assetAt(a, 0)); } else { i0 = max_uint256; }
    if (len > 1 && marketListed(assetAt(a, 1))) { i1 = incentiveFor(assetAt(a, 1)); } else { i1 = max_uint256; }
    return i0 < i1 ? i0 : i1;
}

/// Whether every listed market in the account's list has been accrued and repriced in this call
function allAssetsRefreshed(address a) returns bool {
    uint256 len = assetsLength(a);
    bool r0;
    bool r1;
    if (len > 0 && marketListed(assetAt(a, 0))) {
        r0 = accruedG[assetAt(a, 0)] && priceUpdatedG[assetAt(a, 0)];
    } else {
        r0 = true;
    }
    if (len > 1 && marketListed(assetAt(a, 1))) {
        r1 = accruedG[assetAt(a, 1)] && priceUpdatedG[assetAt(a, 1)];
    } else {
        r1 = true;
    }
    return r0 && r1;
}

function requireNotRefreshed(address a) {
    if (assetsLength(a) > 0) {
        require !accruedG[assetAt(a, 0)] && !priceUpdatedG[assetAt(a, 0)];
    }
    if (assetsLength(a) > 1) {
        require !accruedG[assetAt(a, 1)] && !priceUpdatedG[assetAt(a, 1)];
    }
}

/// No debt and no vTokens left in any listed market of the account's list
function accountCleared(address a) returns bool {
    uint256 len = assetsLength(a);
    bool c0;
    bool c1;
    if (len > 0 && marketListed(assetAt(a, 0))) {
        c0 = vBorrowsG[assetAt(a, 0)][a] == 0 && vTokensG[assetAt(a, 0)][a] == 0;
    } else {
        c0 = true;
    }
    if (len > 1 && marketListed(assetAt(a, 1))) {
        c1 = vBorrowsG[assetAt(a, 1)][a] == 0 && vTokensG[assetAt(a, 1)][a] == 0;
    } else {
        c1 = true;
    }
    return c0 && c1;
}

function noDebtLeft(address a) returns bool {
    uint256 len = assetsLength(a);
    bool c0;
    bool c1;
    if (len > 0 && marketListed(assetAt(a, 0))) { c0 = vBorrowsG[assetAt(a, 0)][a] == 0; } else { c0 = true; }
    if (len > 1 && marketListed(assetAt(a, 1))) { c1 = vBorrowsG[assetAt(a, 1)][a] == 0; } else { c1 = true; }
    return c0 && c1;
}

/* ---------- normal and forced liquidation ---------- */

/// A normal liquidation needs a shortfall (liquidation threshold, spot prices), collateral above
/// `minLiquidatableCollateral`, and a repayment within the close factor. A forced one (forced liquidation on for the
/// borrowed market, or the batch path that skips the check) only needs the repayment within the debt.
rule liquidateHookChecks(env e, address borrowed, address collateral, address borrower, uint256 repay, bool skip) {
    require assetsLength(borrower) <= 2; // loop bound
    bool forced = skip || isForcedLiquidationEnabled(borrowed);
    uint256 balance = vBorrowsG[borrowed][borrower];
    mathint collateralValue = totalCollateralCVL(borrower);
    preLiquidateHook(e, borrowed, collateral, borrower, repay, skip);
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(borrower);
    assert marketListed(borrowed) && marketListed(collateral) && !actionPausedFlag(borrowed, LIQUIDATE());
    assert !forced => collateralValue > to_mathint(minLiquidatableCollateral()) && shortfall > 0;
    assert !forced => to_mathint(repay) <= (closeFactorMantissa() * balance) / MANTISSA();
    assert forced => repay <= balance;
}

rule liquidateHookNormalSatisfy(env e, address borrowed, address collateral, address borrower, uint256 repay) {
    require !isForcedLiquidationEnabled(borrowed);
    preLiquidateHook(e, borrowed, collateral, borrower, repay, false);
    satisfy repay > 0;
}

/// Forced liquidation is per market, can repay the whole debt, and reaches an account below the minimum collateral
rule liquidateHookForcedSatisfy(env e, address borrowed, address collateral, address borrower, uint256 repay) {
    require isForcedLiquidationEnabled(borrowed) && !isForcedLiquidationEnabled(collateral);
    require assetsLength(borrower) <= 2;
    mathint collateralValue = totalCollateralCVL(borrower);
    preLiquidateHook(e, borrowed, collateral, borrower, repay, false);
    satisfy repay == vBorrowsG[borrowed][borrower] && repay > 0 &&
        collateralValue <= to_mathint(minLiquidatableCollateral());
}

rule liquidateHookSkipSatisfy(env e, address borrowed, address collateral, address borrower, uint256 repay) {
    require !isForcedLiquidationEnabled(borrowed);
    preLiquidateHook(e, borrowed, collateral, borrower, repay, true);
    satisfy repay > 0;
}

/* ---------- seize amount ---------- */

/// The seize amount is the contract formula with one rounding: repay x incentive x borrowed price, divided by
/// collateral price x exchange rate, rounded down once. So the seized value is at most repay x incentive.
rule seizeTokensMatchFormula(env e, address borrowed, address collateral, uint256 repay) {
    uint256 err;
    uint256 tokens;
    err, tokens = liquidateCalculateSeizeTokens(e, borrowed, collateral, repay);
    mathint numerator = repay * incentiveFor(collateral) * spotPriceG[borrowed];
    mathint denominator = spotPriceG[collateral] * vRateG[collateral];
    assert err == 0;
    assert to_mathint(tokens) == numerator / denominator;
    assert tokens * denominator <= numerator;
}

rule seizeTokensSatisfy(env e, address borrowed, address collateral, uint256 repay) {
    uint256 err;
    uint256 tokens;
    err, tokens = liquidateCalculateSeizeTokens(e, borrowed, collateral, repay);
    satisfy tokens > 0 && borrowed != collateral;
}

/// Collateral is seized only from a listed market the borrower entered, in the same pool as the debt
rule seizeSamePool(env e, address collateral, address seizer, address liquidator, address borrower) {
    preSeizeHook(e, collateral, seizer, liquidator, borrower);
    assert marketListed(collateral) && membership(collateral, borrower);
    assert seizer == currentContract => vComptrollerG[collateral] == currentContract;
    assert seizer != currentContract =>
        marketListed(seizer) && vComptrollerG[collateral] == vComptrollerG[seizer];
}

rule seizeSamePoolMarketSatisfy(env e, address collateral, address seizer, address liquidator, address borrower) {
    preSeizeHook(e, collateral, seizer, liquidator, borrower);
    satisfy seizer != currentContract && seizer != collateral;
}

rule seizeSamePoolComptrollerSatisfy(env e, address collateral, address liquidator, address borrower) {
    preSeizeHook(e, collateral, currentContract, liquidator, borrower);
    satisfy true;
}

/// A heal seizes exactly the borrower's whole balance of each entered market; the protocol cut is burned, so total
/// vTokens fall by exactly that cut and the healer receives the rest. The cut formula is `VToken._seize`'s.
rule healSeizesWholeBalance(env e, address u, address m) {
    address liq = e.msg.sender;
    requireDistinctAssets(u);
    require assetsLength(u) >= 1 && assetAt(u, 0) == m && marketListed(m) && liq != u;
    uint256 tokens = vTokensG[m][u];
    uint256 supply = vTotalSupplyG[m];
    uint256 liqTokens = vTokensG[m][liq];
    mathint seized = seizedFromG[m][u];
    healAccount(e, u);
    // A zero incentive only lets the heal through when nothing is seized, so the cut is then 0
    uint256 incentive = incentiveFor(m);
    mathint cut;
    if (incentive == 0) { cut = 0; } else { cut = ((tokens * vSeizeShareG[m]) / MANTISSA() * MANTISSA()) / incentive; }
    assert seizedFromG[m][u] == seized + tokens;
    assert to_mathint(vTotalSupplyG[m]) == supply - cut;
    assert to_mathint(vTokensG[m][liq]) == liqTokens + tokens - cut;
}

rule healSeizesSatisfy(env e, address u, address m) {
    require assetsLength(u) >= 1 && assetAt(u, 0) == m;
    uint256 tokens = vTokensG[m][u];
    healAccount(e, u);
    satisfy tokens > 0 && vSeizeShareG[m] > 0;
}

/* ---------- heal ---------- */

/// A heal works only on an account in shortfall whose collateral is at most `minLiquidatableCollateral`
rule healOnlySmallShortfallAccounts(env e, address u) {
    require assetsLength(u) <= 2; // loop bound
    mathint collateralValue = totalCollateralCVL(u);
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(u);
    healAccount(e, u);
    assert collateralValue <= to_mathint(minLiquidatableCollateral()) && shortfall > 0;
}

rule healSatisfy(env e, address u) {
    require assetsLength(u) == 2;
    healAccount(e, u);
    satisfy vBorrowsG[assetAt(u, 0)][u] == 0;
}

/// After a heal the account has no debt and no vTokens in any listed market of its list
rule healClearsAccount(env e, address u) {
    require assetsLength(u) <= 2; // loop bound
    healAccount(e, u);
    assert accountCleared(u);
}

/// A heal accrues and reprices every market of the account before it decides
rule healRefreshesBeforeDeciding(env e, address u) {
    require assetsLength(u) <= 2; // loop bound
    requireNotRefreshed(u);
    healAccount(e, u);
    assert allAssetsRefreshed(u);
}

rule healRepaymentSatisfy(env e, address u, address m) {
    require assetsLength(u) >= 1 && assetAt(u, 0) == m;
    mathint repaid0 = healRepaidG[m][u];
    healAccount(e, u);
    satisfy healRepaidG[m][u] - repaid0 > 0;
}

/// A heal is blocked while seizing is paused in a market where the account holds vTokens
rule healBlockedWhenSeizePaused(env e, address u, address m) {
    require assetsLength(u) >= 1 && assetAt(u, 0) == m && marketListed(m);
    require vTokensG[m][u] > 0 && actionPausedFlag(m, SEIZE());
    healAccount@withrevert(e, u);
    assert lastReverted;
}

/* ---------- liquidateAccount ---------- */

rule liquidateAccountSatisfy(env e, address b, ComptrollerStorage.LiquidationOrder[] orders) {
    require orders.length == 2;
    liquidateAccount(e, b, orders);
    satisfy orders[0].vTokenBorrowed != orders[1].vTokenBorrowed;
}

/// Self liquidation, a zero amount or the max amount in any order makes a batch liquidation revert
rule liquidateAccountRejectsBadOrders(env e, address b, ComptrollerStorage.LiquidationOrder[] orders) {
    require orders.length >= 1 && orders.length <= 2;
    bool bad0 = orders[0].repayAmount == 0 || orders[0].repayAmount == max_uint256;
    bool bad1;
    if (orders.length == 2) {
        bad1 = orders[1].repayAmount == 0 || orders[1].repayAmount == max_uint256;
    } else {
        bad1 = false;
    }
    bool bad = b == e.msg.sender || bad0 || bad1;
    liquidateAccount@withrevert(e, b, orders);
    assert bad => lastReverted;
}

/// A batch liquidation is blocked while liquidations are paused in a market the account owes
rule liquidateAccountBlockedWhenPaused(env e, address b, address m, ComptrollerStorage.LiquidationOrder[] orders) {
    require assetsLength(b) <= 2 && orders.length <= 2; // loop bound
    require assetsLength(b) >= 1 && assetAt(b, 0) == m && marketListed(m);
    require vBorrowsG[m][b] > 0 && actionPausedFlag(m, LIQUIDATE());
    liquidateAccount@withrevert(e, b, orders);
    assert lastReverted;
}

/* ---------- liquidation improves health ---------- */

rule liquidationImprovesSatisfy(address borrowed, address collateral, address liquidator, address borrower, uint256 repay) {
    requireDistinctAssets(borrower);
    require inAssets(borrower, borrowed) && inAssets(borrower, collateral) && borrowed != collateral;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(borrower);
    forceLiquidateCVL(borrowed, liquidator, borrower, repay, collateral, false);
    uint256 err1; uint256 liquidity1; uint256 shortfall1;
    err1, liquidity1, shortfall1 = getAccountLiquidity(borrower);
    satisfy shortfall1 < shortfall;
}

/// Without the bound a liquidation can make the account worse
rule liquidationWorsensWithUnsafeParams(address borrowed, address collateral, address liquidator, address borrower, uint256 repay) {
    requireDistinctAssets(borrower);
    require inAssets(borrower, borrowed) && inAssets(borrower, collateral);
    require marketLT(collateral) * incentiveFor(collateral) >= MANTISSA() * MANTISSA();
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(borrower);
    forceLiquidateCVL(borrowed, liquidator, borrower, repay, collateral, false);
    uint256 err1; uint256 liquidity1; uint256 shortfall1;
    err1, liquidity1, shortfall1 = getAccountLiquidity(borrower);
    satisfy shortfall1 > shortfall + 1;
}

/* ---------- who can take your vTokens ---------- */

/// `liquidateAccount(address,(address,address,uint256)[])`. Raw selector: the order struct lives in a different
/// storage contract on each harness.
definition isLiquidateAccount(method f) returns bool = f.selector == 0x2bce219c;

/// No Comptroller function raises an account's debt. Only a heal or a batch liquidation lowers its vTokens, called
/// by someone else, and only while the account is in shortfall.
rule onlyLiquidationLowersBalance(env e, method f, calldataarg args, address u, address m) filtered { f -> !f.isView } {
    require assetsLength(u) <= 2; // loop bound
    uint256 tokens = vTokensG[m][u];
    uint256 debt = vBorrowsG[m][u];
    storage init = lastStorage;
    f(e, args);
    assert vBorrowsG[m][u] <= debt;
    bool lowered = vTokensG[m][u] < tokens;
    assert lowered => (f.selector == sig:healAccount(address).selector ||
        isLiquidateAccount(f)) &&
        e.msg.sender != u;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(u) at init;
    assert lowered => shortfall > 0;
}

rule onlyLiquidationLowersSatisfy(env e, address u, address m) {
    uint256 tokens = vTokensG[m][u];
    healAccount(e, u);
    satisfy vTokensG[m][u] < tokens;
}

rule onlyLiquidationLowersByLiquidateAccountSatisfy(env e, method f, calldataarg args, address u, address m) filtered {
    f -> isLiquidateAccount(f)
} {
    uint256 tokens = vTokensG[m][u];
    f(e, args);
    satisfy vTokensG[m][u] < tokens;
}
