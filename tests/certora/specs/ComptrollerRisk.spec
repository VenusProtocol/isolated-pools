import "ComptrollerHelpers.spec";

/*
 * Risk parameter bounds and access control of the pool Comptroller. Runs unchanged on the plain Comptroller and on
 * the SpokeComptroller. Rules that call a function only one of them has (`optional` in ComptrollerHelpers.spec) are skipped on the other.
 *
 * The bounds are stated for every market slot, listed or not: `supportMarket` resets the factors to 0 and
 * `unlistMarket` keeps them, so the stronger form is the inductive one.
 * `incentiveFor(m)` is the incentive a seize of market `m` uses: the pool value on the plain Comptroller, the
 * market's own value (or the pool value when it has none) on the SpokeComptroller.
 */

/* ---------- bounds ---------- */

/// Collateral factor at most 95%, and collateral factor <= liquidation threshold <= 100%
invariant collateralFactorBounded(address m)
    to_mathint(marketCF(m)) <= 95 * 10^16 && marketCF(m) <= marketLT(m) && to_mathint(marketLT(m)) <= MANTISSA();

/// An incentive, once set, is at least 100%: a liquidator never gets less collateral than the debt it repaid
invariant incentiveAtLeastOne(address m)
    incentiveFor(m) == 0 || to_mathint(incentiveFor(m)) >= MANTISSA();

/// Once set, the close factor lies in [5%, 90%]; before the first set it is 0
invariant closeFactorBounded()
    closeFactorMantissa() == 0 ||
    (to_mathint(closeFactorMantissa()) >= 5 * 10^16 && to_mathint(closeFactorMantissa()) <= 9 * 10^17);

/// The market list and the reward distributor list never outgrow the loop limit
invariant listsWithinLoopLimit()
    allMarketsLength() <= maxLoopsLimit() && rewardsDistributorsLength() <= maxLoopsLimit();

/// Reachability: each bounded value can be set to a nonzero value
rule collateralFactorSetSatisfy(env e, address vToken, uint256 cf, uint256 lt) {
    setCollateralFactor(e, vToken, cf, lt);
    satisfy marketCF(vToken) == cf && cf > 0 && lt > cf;
}

rule liquidationIncentiveSetSatisfy(env e, uint256 li) {
    address m;
    setLiquidationIncentive(e, li);
    satisfy incentiveFor(m) == li && li > 0;
}

rule closeFactorSetSatisfy(env e, uint256 cf) {
    setCloseFactor(e, cf);
    satisfy closeFactorMantissa() == cf && cf > 0;
}

rule marketListedSatisfy(env e, address vToken) {
    uint256 len = allMarketsLength();
    supportMarket(e, vToken);
    satisfy allMarketsLength() == assert_uint256(len + 1) && len > 0;
}

rule rewardsDistributorAddedSatisfy(env e, address d) {
    uint256 len = rewardsDistributorsLength();
    addRewardsDistributor(e, d);
    satisfy rewardsDistributorsLength() == assert_uint256(len + 1) && len > 0;
}

/* ---------- access ---------- */

/// Every admin function reverts for a caller without its role: the Access Control Manager's answer, the owner,
/// the pool registry (`supportMarket`) or the pending owner (`acceptOwnership`)
rule adminFunctionsRejectWrongCaller(env e, method f, calldataarg args) filtered { f -> isAdminFn(f) } {
    bool authorized =
        (isAclFn(f) && aclAllowedG[e.msg.sender]) ||
        (isOwnerFn(f) && e.msg.sender == owner()) ||
        (f.selector == sig:supportMarket(address).selector && e.msg.sender == poolRegistry()) ||
        (f.selector == sig:acceptOwnership().selector && e.msg.sender == pendingOwner());
    f@withrevert(e, args);
    assert !authorized => lastReverted;
}

rule adminFunctionsSatisfy(env e, method f, calldataarg args) filtered { f -> isAdminFn(f) } {
    f@withrevert(e, args);
    satisfy !lastReverted;
}

/// Storage-side check that the list above misses nothing: no function changes an admin setting unless the caller
/// is the owner, the pool registry or allowed by the Access Control Manager
rule adminStateChangesOnlyByAdmin(env e, method f, calldataarg args, address m, uint8 action)
    filtered { f -> !f.isView && !isInitialize(f) }
{
    require action <= 8;
    address oracle0 = oracle();
    uint256 close0 = closeFactorMantissa();
    uint256 minLiq0 = minLiquidatableCollateral();
    uint256 loops0 = maxLoopsLimit();
    address acm0 = accessControlManager();
    address owner0 = owner();
    bool listed0 = marketListed(m);
    uint256 cf0 = marketCF(m);
    uint256 lt0 = marketLT(m);
    uint256 inc0 = incentiveFor(m);
    uint256 borrowCap0 = borrowCaps(m);
    uint256 supplyCap0 = supplyCaps(m);
    bool paused0 = actionPausedFlag(m, action);
    bool forced0 = isForcedLiquidationEnabled(m);
    bool distributor0 = rewardsDistributorKnown(m);

    f(e, args);

    bool admin = aclAllowedG[e.msg.sender] || e.msg.sender == owner0 || e.msg.sender == poolRegistry();
    bool changed =
        oracle() != oracle0 || closeFactorMantissa() != close0 || minLiquidatableCollateral() != minLiq0 ||
        maxLoopsLimit() != loops0 || accessControlManager() != acm0 || marketListed(m) != listed0 ||
        marketCF(m) != cf0 || marketLT(m) != lt0 || incentiveFor(m) != inc0 || borrowCaps(m) != borrowCap0 ||
        supplyCaps(m) != supplyCap0 || actionPausedFlag(m, action) != paused0 ||
        isForcedLiquidationEnabled(m) != forced0 || rewardsDistributorKnown(m) != distributor0;
    assert changed => admin;
    // Ownership moves only to the pending owner, by its own call, or is renounced by the owner
    assert owner() != owner0 => e.msg.sender == owner0 || e.msg.sender == owner();
}

/// Plain pool only: the Prime address changes only by the owner
rule primeChangesOnlyByOwner(env e, method f, calldataarg args) filtered { f -> !f.isView && !isInitialize(f) } {
    address prime0 = prime();
    address owner0 = owner();
    f(e, args);
    assert prime() != prime0 => e.msg.sender == owner0;
}

/// Spoke pool only: the allowlists and the deviation bounded oracle change only by an admin
rule spokeStateChangesOnlyByAdmin(env e, method f, calldataarg args, address m, address a)
    filtered { f -> !f.isView && !isInitialize(f) }
{
    bool supplyList0 = isSupplyAllowlistEnabled(m);
    bool supplier0 = isAllowedSupplier(m, a);
    bool liqList0 = isLiquidationAllowlistEnabled();
    bool liquidator0 = isAllowedLiquidator(a);
    uint256 marketInc0 = liquidationIncentives(m);
    address bounded0 = deviationBoundedOracle();
    address owner0 = owner();

    f(e, args);

    bool acl = aclAllowedG[e.msg.sender];
    assert isSupplyAllowlistEnabled(m) != supplyList0 => acl;
    assert isAllowedSupplier(m, a) != supplier0 => acl;
    assert isLiquidationAllowlistEnabled() != liqList0 => acl;
    assert isAllowedLiquidator(a) != liquidator0 => acl;
    assert liquidationIncentives(m) != marketInc0 => acl;
    assert deviationBoundedOracle() != bounded0 => e.msg.sender == owner0;
}
