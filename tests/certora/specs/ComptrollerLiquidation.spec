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

/// Whether no listed market of the account's list had its snapshot read before it was accrued, or its spot price
/// read before its price was pushed, in this call
function noReadBeforeRefresh(address a) returns bool {
    uint256 len = assetsLength(a);
    bool r0;
    bool r1;
    if (len > 0 && marketListed(assetAt(a, 0))) {
        r0 = !snapshotReadBeforeAccrueG[assetAt(a, 0)] && !spotReadBeforeUpdateG[assetAt(a, 0)];
    } else {
        r0 = true;
    }
    if (len > 1 && marketListed(assetAt(a, 1))) {
        r1 = !snapshotReadBeforeAccrueG[assetAt(a, 1)] && !spotReadBeforeUpdateG[assetAt(a, 1)];
    } else {
        r1 = true;
    }
    return r0 && r1;
}

function requireNotRefreshed(address a) {
    if (assetsLength(a) > 0) {
        require !accruedG[assetAt(a, 0)] && !priceUpdatedG[assetAt(a, 0)];
        require !snapshotReadBeforeAccrueG[assetAt(a, 0)] && !spotReadBeforeUpdateG[assetAt(a, 0)];
    }
    if (assetsLength(a) > 1) {
        require !accruedG[assetAt(a, 1)] && !priceUpdatedG[assetAt(a, 1)];
        require !snapshotReadBeforeAccrueG[assetAt(a, 1)] && !spotReadBeforeUpdateG[assetAt(a, 1)];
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

/// A heal accrues and reprices every market of the account before it decides: no balance or spot price of those
/// markets is read before its refresh
rule healRefreshesBeforeDeciding(env e, address u) {
    require assetsLength(u) <= 2; // loop bound
    requireNotRefreshed(u);
    healAccount(e, u);
    assert allAssetsRefreshed(u);
    assert noReadBeforeRefresh(u);
}

/// Each heal repayment rounds against the healer: it is at least the borrow's share of the debt the collateral
/// can clear (`maxClearableDebt`), rounded up. Spoke pool only: the plain pool rounds it down.
rule healRepaymentRoundsUp(env e, address u, address m) {
    requireDistinctAssets(u);
    require assetsLength(u) >= 1 && assetAt(u, 0) == m && marketListed(m);
    mathint debt = totalDebtCVL(u);
    mathint clearable = totalClearableCVL(u);
    uint256 balance = vBorrowsG[m][u];
    mathint repaid0 = healRepaidG[m][u];
    healAccount(e, u);
    mathint repaid = healRepaidG[m][u] - repaid0;
    assert repaid * debt >= balance * clearable;
}
rule healRepaymentRoundsUpSatisfy(env e, address u, address m) {
    requireDistinctAssets(u);
    require assetsLength(u) >= 1 && assetAt(u, 0) == m && marketListed(m);
    mathint repaid0 = healRepaidG[m][u];
    healAccount(e, u);
    satisfy healRepaidG[m][u] > repaid0;
}

rule healRepaymentSatisfy(env e, address u, address m) {
    require assetsLength(u) >= 1 && assetAt(u, 0) == m;
    mathint repaid0 = healRepaidG[m][u];
    healAccount(e, u);
    satisfy healRepaidG[m][u] - repaid0 > 0;
}

/// A heal is blocked while liquidations are paused in a market the account owes. Spoke pool only: the plain
/// pool's heal does not check the liquidation pause.
rule healBlockedWhenLiquidatePaused(env e, address u, address m) {
    require assetsLength(u) >= 1 && assetAt(u, 0) == m && marketListed(m);
    require vBorrowsG[m][u] > 0 && actionPausedFlag(m, LIQUIDATE());
    healAccount@withrevert(e, u);
    assert lastReverted;
}
rule healBlockedWhenLiquidatePausedSatisfy(env e, address u, address m) {
    require assetsLength(u) >= 1 && assetAt(u, 0) == m && marketListed(m);
    require vBorrowsG[m][u] > 0 && actionPausedFlag(m, LIQUIDATE());
    healAccount@withrevert(e, u);
    satisfy lastReverted;
}

/// A heal is blocked while seizing is paused in a market where the account holds vTokens
rule healBlockedWhenSeizePaused(env e, address u, address m) {
    require assetsLength(u) >= 1 && assetAt(u, 0) == m && marketListed(m);
    require vTokensG[m][u] > 0 && actionPausedFlag(m, SEIZE());
    healAccount@withrevert(e, u);
    assert lastReverted;
}

/* ---------- liquidateAccount ---------- */

/// A batch liquidation works only on an account in shortfall whose collateral is at most `minLiquidatableCollateral`
rule liquidateAccountOnlySmallShortfallAccounts(env e, address b, ComptrollerStorage.LiquidationOrder[] orders) {
    require assetsLength(b) <= 2 && orders.length <= 2; // loop bound
    mathint collateralValue = totalCollateralCVL(b);
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(b);
    liquidateAccount(e, b, orders);
    assert collateralValue <= to_mathint(minLiquidatableCollateral()) && shortfall > 0;
}

/// A batch liquidation works only when the collateral is worth more than the debt x incentive (lowest incentive of
/// the account's markets)
rule liquidateAccountOnlyWhenCollateralCovers(env e, address b, ComptrollerStorage.LiquidationOrder[] orders) {
    require assetsLength(b) <= 2 && orders.length <= 2; // loop bound
    mathint collateralValue = totalCollateralCVL(b);
    mathint debt = totalDebtCVL(b);
    mathint minIncentive = minIncentiveCVL(b);
    liquidateAccount(e, b, orders);
    assert debt * minIncentive < collateralValue * MANTISSA();
}

/// A batch liquidation leaves no debt in any listed market of the account's list
rule liquidateAccountClearsDebt(env e, address b, ComptrollerStorage.LiquidationOrder[] orders) {
    require assetsLength(b) <= 2 && orders.length <= 2; // loop bound
    liquidateAccount(e, b, orders);
    assert noDebtLeft(b);
}

rule liquidateAccountSatisfy(env e, address b, ComptrollerStorage.LiquidationOrder[] orders) {
    require orders.length == 2;
    liquidateAccount(e, b, orders);
    satisfy orders[0].vTokenBorrowed != orders[1].vTokenBorrowed;
}

/// A batch liquidation accrues and reprices every market of the account before it decides: no balance or spot price
/// of those markets is read before its refresh. Spoke pool only: the plain pool takes its snapshot first and only
/// refreshes the markets its orders touch.
rule liquidateAccountRefreshesBeforeDeciding(env e, address b, ComptrollerStorage.LiquidationOrder[] orders) {
    require assetsLength(b) <= 2 && orders.length <= 2; // loop bound
    requireNotRefreshed(b);
    liquidateAccount(e, b, orders);
    assert allAssetsRefreshed(b);
    assert noReadBeforeRefresh(b);
}
rule liquidateAccountRefreshesBeforeDecidingSatisfy(env e, address b, ComptrollerStorage.LiquidationOrder[] orders) {
    require assetsLength(b) <= 2 && orders.length <= 2; // loop bound
    requireNotRefreshed(b);
    liquidateAccount(e, b, orders);
    satisfy assetsLength(b) == 2 && allAssetsRefreshed(b);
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

/// A normal liquidation never raises the shortfall by more than 1 (rounding) when the borrowed and the collateral
/// market are both in the account's list, provided the collateral market's liquidation threshold x incentive is
/// under 100%. That bound is a named assumption, not proved here: it is the risk parameter setting every listed
/// market is expected to meet.
/// Proved in three steps, each its own rule:
///   1. `accountLiquidityMatchesFormula`: shortfall = max(0, D - C), D and C summed per list entry.
///   2. `liquidationMovesOnlyRepaidAndSeized`: the liquidation lowers the borrowed debt by the repaid amount R and the
///      collateral vTokens by the seize amount S for R, and nothing else these sums read; `seizeTokensMatchFormula`
///      gives S.
///   3. `liquidationShortfallStep`: with that R and S, C falls by at most D's fall + 1 at the rate before the call.
///      The collateral rate can only rise in step 2, which only raises C after the call.
/// The list has no duplicates (`membershipMatchesAssets`, ComptrollerPolicy.spec), so each market is one term, and
/// D - C rises by at most 1.

/// Collateral value of `a` in `m` at spot weighted by `w` (`weightedCollateral` term of the snapshot, each product
/// rounded down)
function weightedValueOf(address m, address a, mathint w) returns mathint {
    if (!marketListed(m)) {
        return 0;
    }
    mathint vTokenPrice = (vRateG[m] * spotPriceG[m]) / MANTISSA();
    mathint weighted = (w * vTokenPrice) / MANTISSA();
    return (weighted * vTokensG[m][a]) / MANTISSA();
}

/// Liquidation threshold weighted collateral value of `a` in `m` at spot (the liquidation check's weight)
function ltValueOf(address m, address a) returns mathint {
    return weightedValueOf(m, a, marketLT(m));
}

/// The liquidation check is the liquidation threshold weighted collateral minus the debt, both at spot, summed over
/// the account's list
rule accountLiquidityMatchesFormula(address a) {
    require assetsLength(a) <= 2; // loop bound
    uint256 len = assetsLength(a);
    mathint c0; mathint c1; mathint d0; mathint d1;
    if (len > 0) { c0 = ltValueOf(assetAt(a, 0), a); d0 = spotDebtOf(assetAt(a, 0), a); } else { c0 = 0; d0 = 0; }
    if (len > 1) { c1 = ltValueOf(assetAt(a, 1), a); d1 = spotDebtOf(assetAt(a, 1), a); } else { c1 = 0; d1 = 0; }
    mathint coll = c0 + c1;
    mathint debt = d0 + d1;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(a);
    assert coll > debt => to_mathint(liquidity) == coll - debt && shortfall == 0;
    assert coll <= debt => liquidity == 0 && to_mathint(shortfall) == debt - coll;
}

rule accountLiquidityMatchesFormulaSatisfy(address a) {
    require assetsLength(a) == 2;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(a);
    satisfy shortfall > 0 && vTokensG[assetAt(a, 0)][a] > 0;
}

/// Plain pool: borrowing power weighs collateral by the collateral factor stored for each market, not by the
/// liquidation threshold, at spot, summed over the account's list (`Comptroller.sol:1314`, `:1707`)
rule borrowingPowerMatchesFormula(address a) {
    require assetsLength(a) <= 2; // loop bound
    uint256 len = assetsLength(a);
    mathint c0; mathint c1; mathint d0; mathint d1;
    if (len > 0) {
        c0 = weightedValueOf(assetAt(a, 0), a, marketCF(assetAt(a, 0)));
        d0 = spotDebtOf(assetAt(a, 0), a);
    } else { c0 = 0; d0 = 0; }
    if (len > 1) {
        c1 = weightedValueOf(assetAt(a, 1), a, marketCF(assetAt(a, 1)));
        d1 = spotDebtOf(assetAt(a, 1), a);
    } else { c1 = 0; d1 = 0; }
    mathint coll = c0 + c1;
    mathint debt = d0 + d1;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(a);
    assert coll > debt => to_mathint(liquidity) == coll - debt && shortfall == 0;
    assert coll <= debt => liquidity == 0 && to_mathint(shortfall) == debt - coll;
}

rule borrowingPowerMatchesFormulaSatisfy(address a) {
    require assetsLength(a) == 2;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(a);
    satisfy liquidity > 0 && marketCF(assetAt(a, 0)) < marketLT(assetAt(a, 0));
}

/// A normal liquidation lowers the borrower's debt in `borrowed` by the amount repaid (at most `repay`) and its
/// vTokens in `collateral` by the seize amount for that repayment, priced at the rates before the call. The
/// collateral's exchange rate can only rise (the protocol's cut leaves rounded down); no other balance of the
/// borrower, exchange rate, liquidation threshold, listing, incentive or list entry changes. Prices are persistent
/// ghosts no hook writes.
rule liquidationMovesOnlyRepaidAndSeized(address borrowed, address collateral, address liquidator, address borrower,
    uint256 repay, address m) {
    uint256 len = assetsLength(borrower);
    address a0; address a1;
    if (len > 0) { require a0 == assetAt(borrower, 0); }
    if (len > 1) { require a1 == assetAt(borrower, 1); }
    uint256 borrows0 = vBorrowsG[borrowed][borrower];
    uint256 tokens0 = vTokensG[collateral][borrower];
    uint256 mBorrows = vBorrowsG[m][borrower];
    uint256 mTokens = vTokensG[m][borrower];
    uint256 rate = vRateG[m];
    uint256 lt = marketLT(m);
    bool listed = marketListed(m);
    uint256 incentive = incentiveFor(collateral);
    storage before = lastStorage;

    forceLiquidateCVL(borrowed, liquidator, borrower, repay, collateral, false);

    mathint repaid = borrows0 - vBorrowsG[borrowed][borrower];
    assert repaid >= 0 && repaid <= to_mathint(repay);
    mathint tokens1 = vTokensG[collateral][borrower];
    assert m != borrowed => vBorrowsG[m][borrower] == mBorrows;
    assert m != collateral => vTokensG[m][borrower] == mTokens;
    assert m != collateral => vRateG[m] == rate;
    assert m == collateral && vTotalSupplyG[collateral] > 0 => vRateG[m] >= rate;
    assert marketLT(m) == lt && marketListed(m) == listed;
    assert incentiveFor(collateral) == incentive;
    assert assetsLength(borrower) == len;
    assert len > 0 => assetAt(borrower, 0) == a0;
    assert len > 1 => assetAt(borrower, 1) == a1;
    // The seize amount is computed before the seize moves the rate, so read it on the state before the call
    env eView;
    require eView.msg.value == 0;
    uint256 err; uint256 seize;
    err, seize = liquidateCalculateSeizeTokens(eView, borrowed, collateral, assert_uint256(repaid)) at before;
    assert tokens0 - tokens1 == to_mathint(seize);
}

rule liquidationMovesOnlyRepaidAndSeizedSatisfy(address borrowed, address collateral, address liquidator,
    address borrower, uint256 repay) {
    require borrowed != collateral;
    uint256 borrows0 = vBorrowsG[borrowed][borrower];
    uint256 tokens0 = vTokensG[collateral][borrower];
    forceLiquidateCVL(borrowed, liquidator, borrower, repay, collateral, false);
    satisfy vBorrowsG[borrowed][borrower] < borrows0 && vTokensG[collateral][borrower] < tokens0;
}

/// Pure arithmetic: repaying `repaid` of `borrows` at price `priceBorrowed` and seizing the contract's seize amount
/// lowers the liquidation weighted collateral term (`ltValueOf`) by at most the debt term's fall (`spotDebtOf`) + 1.
/// The step asserts are the proof: debt fall >= repaid value - 1, collateral fall <= seized weighted value + 1, and
/// seized weighted value <= repaid value because threshold x incentive < 100%.
/// A successful seize has a nonzero collateral price (`_safeGetUnderlyingPrice` reverts on zero) and divides by the
/// exchange rate, and seizes at most the borrower's vTokens.
rule liquidationShortfallStep(uint256 priceBorrowed, uint256 borrows, uint256 repaid, uint256 incentive,
    uint256 rate, uint256 priceCollateral, uint256 lt, uint256 tokens) {
    require repaid <= borrows;
    require priceCollateral > 0 && rate > 0;
    require lt * incentive < MANTISSA() * MANTISSA(); // named assumption, see above
    mathint seized = (repaid * incentive * priceBorrowed) / (priceCollateral * rate);
    require seized <= to_mathint(tokens);
    mathint debtFall = (priceBorrowed * borrows) / MANTISSA() - (priceBorrowed * (borrows - repaid)) / MANTISSA();
    mathint weighted = (lt * ((rate * priceCollateral) / MANTISSA())) / MANTISSA();
    mathint collateralFall = (weighted * tokens) / MANTISSA() - (weighted * (tokens - seized)) / MANTISSA();

    assert debtFall * MANTISSA() + MANTISSA() > priceBorrowed * repaid;
    assert collateralFall * MANTISSA() < weighted * seized + MANTISSA();
    assert weighted * MANTISSA() * MANTISSA() <= lt * rate * priceCollateral;
    assert seized * priceCollateral * rate <= repaid * incentive * priceBorrowed;
    assert weighted * seized <= priceBorrowed * repaid;
    assert collateralFall <= debtFall + 1;
}

rule liquidationShortfallStepSatisfy(uint256 priceBorrowed, uint256 borrows, uint256 repaid, uint256 incentive,
    uint256 rate, uint256 priceCollateral, uint256 lt, uint256 tokens) {
    require repaid <= borrows && priceCollateral > 0 && rate > 0 && lt * incentive < MANTISSA() * MANTISSA();
    mathint seized = (repaid * incentive * priceBorrowed) / (priceCollateral * rate);
    require seized <= to_mathint(tokens);
    mathint debtFall = (priceBorrowed * borrows) / MANTISSA() - (priceBorrowed * (borrows - repaid)) / MANTISSA();
    mathint weighted = (lt * ((rate * priceCollateral) / MANTISSA())) / MANTISSA();
    mathint collateralFall = (weighted * tokens) / MANTISSA() - (weighted * (tokens - seized)) / MANTISSA();
    satisfy collateralFall > 0 && debtFall > collateralFall;
}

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
