import "VTokenCommon.spec";

/*
 * Access control of every restricted market function.
 * Roles: owner (`onlyOwner`, `sweepToken`), pending owner (`acceptOwnership`), Access Control Manager
 * (`_checkAccessAllowed`, answered by `aclAllowedG[caller]`), Comptroller (`healBorrow`, `forceLiquidateBorrow`),
 * Shortfall (`badDebtRecovered`), and `initialize` (once, on an uninitialized market).
 * The Access Control Manager summary ignores the signature string. The strings at VToken.sol:473, 494, 535, 708
 * and 721 match their function signatures (checked by hand).
 */

/// Every admin value changes only when the caller holds the role its setter checks. `initialize` is filtered: it
/// sets every value once, on an uninitialized market (`initializeOnlyOnUninitialized`).
rule adminValuesChangeOnlyByAuthorizedCaller(env e, method f, calldataarg args) filtered {
    f -> !f.isView && f.contract == currentContract && !isInitialize(f)
} {
    address sender = e.msg.sender;
    address owner0 = owner();
    address pending0 = pendingOwner();
    bool acl = aclAllowedG[sender];

    address comptroller0 = comptroller();
    address underlying0 = underlying();
    uint256 initialRate0 = initialExchangeRate();
    address model0 = interestRateModel();
    uint256 reserveFactor0 = reserveFactorMantissa();
    uint256 seizeShare0 = protocolSeizeShareMantissa();
    uint256 delta0 = reduceReservesBlockDelta();
    address acm0 = accessControlManager();
    address psr0 = protocolShareReserve();
    address shortfall0 = shortfall();

    f(e, args);

    // `acceptOwnership` (pending owner) or `renounceOwnership` (owner)
    assert owner() != owner0 => sender == pending0 || sender == owner0;
    // `transferOwnership` (owner); `acceptOwnership` and `renounceOwnership` clear it
    assert pendingOwner() != pending0 => sender == owner0 || sender == pending0;
    assert accessControlManager() != acm0 => sender == owner0;
    assert protocolShareReserve() != psr0 => sender == owner0;
    assert shortfall() != shortfall0 => sender == owner0;
    assert interestRateModel() != model0 => acl;
    assert reserveFactorMantissa() != reserveFactor0 => acl;
    assert protocolSeizeShareMantissa() != seizeShare0 => acl;
    assert reduceReservesBlockDelta() != delta0 => acl;
    // Set only by `initialize`
    assert comptroller() == comptroller0;
    assert underlying() == underlying0;
    assert initialExchangeRate() == initialRate0;
}

rule adminValuesChangeSatisfy(env e, uint256 newFactor) {
    uint256 reserveFactor0 = reserveFactorMantissa();
    setReserveFactor(e, newFactor);
    satisfy reserveFactorMantissa() != reserveFactor0;
}

/// `initialize` runs only on a market whose borrow index and accrual block are still 0
rule initializeOnlyOnUninitialized(env e, method f, calldataarg args) filtered { f -> isInitialize(f) } {
    uint256 index0 = borrowIndex();
    uint256 block0 = accrualBlockNumber();
    f@withrevert(e, args);
    assert !lastReverted => index0 == 0 && block0 == 0;
}

rule initializeOnlyOnUninitializedSatisfy(env e, method f, calldataarg args) filtered { f -> isInitialize(f) } {
    f@withrevert(e, args);
    satisfy !lastReverted;
}

definition isAclGated(method f) returns bool =
    f.selector == sig:setProtocolSeizeShare(uint256).selector ||
    f.selector == sig:setReserveFactor(uint256).selector ||
    f.selector == sig:setInterestRateModel(address).selector ||
    f.selector == sig:syncCash().selector ||
    f.selector == sig:setReduceReservesBlockDelta(uint256).selector;

definition isOwnerOnly(method f) returns bool =
    f.selector == sig:setProtocolShareReserve(address).selector ||
    f.selector == sig:setShortfallContract(address).selector ||
    f.selector == sig:sweepToken(address).selector ||
    f.selector == sig:setAccessControlManager(address).selector ||
    f.selector == sig:transferOwnership(address).selector ||
    f.selector == sig:renounceOwnership().selector;

definition isComptrollerOnly(method f) returns bool =
    f.selector == sig:healBorrow(address, address, uint256).selector ||
    f.selector == sig:forceLiquidateBorrow(address, address, uint256, address, bool).selector;

/// Each Access Control Manager gated function runs only for an allowed caller
rule aclFunctionsRejectOthers(env e, method f, calldataarg args) filtered { f -> isAclGated(f) } {
    bool acl = aclAllowedG[e.msg.sender];
    f@withrevert(e, args);
    assert !lastReverted => acl;
}

rule aclFunctionsSatisfy(env e, method f, calldataarg args) filtered { f -> isAclGated(f) } {
    f@withrevert(e, args);
    satisfy !lastReverted;
}

/// Each owner function runs only for the owner
rule ownerFunctionsRejectOthers(env e, method f, calldataarg args) filtered { f -> isOwnerOnly(f) } {
    address owner0 = owner();
    f@withrevert(e, args);
    assert !lastReverted => e.msg.sender == owner0;
}

rule ownerFunctionsSatisfy(env e, method f, calldataarg args) filtered { f -> isOwnerOnly(f) } {
    f@withrevert(e, args);
    satisfy !lastReverted;
}

/// `acceptOwnership` runs only for the pending owner
rule acceptOwnershipOnlyPending(env e) {
    address pending0 = pendingOwner();
    acceptOwnership@withrevert(e);
    assert !lastReverted => e.msg.sender == pending0 && owner() == pending0;
}

rule acceptOwnershipSatisfy(env e) {
    acceptOwnership@withrevert(e);
    satisfy !lastReverted;
}

/// `healBorrow` and `forceLiquidateBorrow` run only for the market's Comptroller
rule comptrollerFunctionsRejectOthers(env e, method f, calldataarg args) filtered { f -> isComptrollerOnly(f) } {
    address comptroller0 = comptroller();
    f@withrevert(e, args);
    assert !lastReverted => e.msg.sender == comptroller0;
}

rule comptrollerFunctionsSatisfy(env e, method f, calldataarg args) filtered { f -> isComptrollerOnly(f) } {
    f@withrevert(e, args);
    satisfy !lastReverted;
}

/// `badDebtRecovered` runs only for the Shortfall contract
rule badDebtRecoveredOnlyShortfall(env e, uint256 amount) {
    address shortfall0 = shortfall();
    badDebtRecovered@withrevert(e, amount);
    assert !lastReverted => e.msg.sender == shortfall0;
}

rule badDebtRecoveredSatisfy(env e, uint256 amount) {
    badDebtRecovered@withrevert(e, amount);
    satisfy !lastReverted && amount > 0;
}

/// Acting for another account needs that account's approval: each Behalf path that moves value out of the
/// account succeeds only for an approved delegate
rule behalfNeedsApprovedDelegate(env e, method f, address account, uint256 amount) filtered {
    f -> f.selector == sig:borrowBehalf(address, uint256).selector ||
         f.selector == sig:redeemBehalf(address, uint256).selector ||
         f.selector == sig:redeemUnderlyingBehalf(address, uint256).selector
} {
    bool approved = approvedDelegateG[account][e.msg.sender];
    if (f.selector == sig:borrowBehalf(address, uint256).selector) {
        borrowBehalf@withrevert(e, account, amount);
    } else if (f.selector == sig:redeemBehalf(address, uint256).selector) {
        redeemBehalf@withrevert(e, account, amount);
    } else {
        redeemUnderlyingBehalf@withrevert(e, account, amount);
    }
    assert !lastReverted => approved;
}

/// One reachability check per path (the filter runs it once for each function)
rule behalfSatisfy(env e, method f, address account, uint256 amount) filtered {
    f -> f.selector == sig:borrowBehalf(address, uint256).selector ||
         f.selector == sig:redeemBehalf(address, uint256).selector ||
         f.selector == sig:redeemUnderlyingBehalf(address, uint256).selector
} {
    if (f.selector == sig:borrowBehalf(address, uint256).selector) {
        borrowBehalf@withrevert(e, account, amount);
    } else if (f.selector == sig:redeemBehalf(address, uint256).selector) {
        redeemBehalf@withrevert(e, account, amount);
    } else {
        redeemUnderlyingBehalf@withrevert(e, account, amount);
    }
    satisfy !lastReverted && account != e.msg.sender && amount > 0;
}

/// Liquidation paths, gated by the Comptroller and checked in their own rules
definition isLiquidationPath(method f) returns bool =
    f.selector == sig:seize(address, address, uint256).selector ||
    f.selector == sig:liquidateBorrow(address, uint256, address).selector ||
    f.selector == sig:forceLiquidateBorrow(address, address, uint256, address, bool).selector;

/// Outside liquidation, another caller lowers an account's vTokens only with that account's consent: an approved
/// delegate, an unlimited allowance, or an allowance that falls by at least the amount taken
rule balanceFallsOnlyWithConsent(env e, method f, calldataarg args, address a) filtered {
    f -> !f.isView && f.contract == currentContract && !isLiquidationPath(f) && !isInitialize(f)
} {
    address s = e.msg.sender;
    require a != s;
    mathint bal0 = accountTokensOf(a);
    mathint allow0 = allowance(a, s);
    bool delegate = approvedDelegateG[a][s];
    f(e, args);
    mathint drop = bal0 - accountTokensOf(a);
    assert drop > 0 => delegate || allow0 == max_uint256 || allow0 - allowance(a, s) >= drop;
}

rule balanceFallsOnlyWithConsentSatisfy(env e, address a, address dst, uint256 amount) {
    require a != e.msg.sender && !approvedDelegateG[a][e.msg.sender];
    uint256 bal0 = accountTokensOf(a);
    transferFrom(e, a, dst, amount);
    satisfy accountTokensOf(a) < bal0;
}
