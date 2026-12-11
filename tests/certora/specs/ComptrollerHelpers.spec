import "ComptrollerSetup.spec";

/*
 * Helpers shared by the Comptroller risk, policy and liquidation specs. Runs on both harnesses.
 *
 * The account helpers walk at most two entries of `accountAssets`, the same bound `loop_iter` 2 puts on every loop
 * over an account's markets, so they match the code on every path the Prover explores. Unlisted entries are skipped,
 * as `getAssetsIn` does. Values are the liquidation threshold snapshot terms, which use spot prices on both pools.
 */

methods {
    function getAccountLiquidity(address) external returns (uint256, uint256, uint256) envfree;
    function getBorrowingPower(address) external returns (uint256, uint256, uint256) envfree;
    function getHypotheticalAccountLiquidity(address, address, uint256, uint256) external
        returns (uint256, uint256, uint256) envfree;

    // Plain pool only
    function setPrimeToken(address) external optional;

    // Spoke pool only
    function enterMarketForAccount(address, address) external optional;
    function setMarketLiquidationIncentive(address, uint256) external optional;
    function setSupplyAllowlistEnabled(address, bool) external optional;
    function setAllowedSupplier(address, address, bool) external optional;
    function setLiquidationAllowlistEnabled(bool) external optional;
    function setAllowedLiquidator(address, bool) external optional;
    function setDeviationBoundedOracle(address) external optional;

    // Read by `setMarketLiquidationIncentive` on the market it configures
    function _.protocolSeizeShareMantissa() external => vSeizeShareG[calledContract] expect uint256;
}

definition MANTISSA() returns mathint = 10^18;

// `Action` values
definition MINT() returns uint8 = 0;
definition REDEEM() returns uint8 = 1;
definition BORROW() returns uint8 = 2;
definition REPAY() returns uint8 = 3;
definition SEIZE() returns uint8 = 4;
definition LIQUIDATE() returns uint8 = 5;
definition TRANSFER() returns uint8 = 6;
definition ENTER_MARKET() returns uint8 = 7;
definition EXIT_MARKET() returns uint8 = 8;

/* ---------- admin functions ---------- */

/// `setActionsPaused(address[],uint8[],bool)`. Written as the raw selector because `Action` is a file level enum
/// whose CVL name would differ between the two harnesses.
definition isSetActionsPaused(method f) returns bool = f.selector == 0x24aaa220;

/// Functions gated by the Access Control Manager, on either Comptroller
definition isAclFn(method f) returns bool =
    f.selector == sig:unlistMarket(address).selector ||
    f.selector == sig:setCloseFactor(uint256).selector ||
    f.selector == sig:setCollateralFactor(address, uint256, uint256).selector ||
    f.selector == sig:setLiquidationIncentive(uint256).selector ||
    f.selector == sig:setMarketBorrowCaps(address[], uint256[]).selector ||
    f.selector == sig:setMarketSupplyCaps(address[], uint256[]).selector ||
    isSetActionsPaused(f) ||
    f.selector == sig:setMinLiquidatableCollateral(uint256).selector ||
    f.selector == sig:setForcedLiquidation(address, bool).selector ||
    f.selector == sig:enterMarketForAccount(address, address).selector ||
    f.selector == sig:setMarketLiquidationIncentive(address, uint256).selector ||
    f.selector == sig:setSupplyAllowlistEnabled(address, bool).selector ||
    f.selector == sig:setAllowedSupplier(address, address, bool).selector ||
    f.selector == sig:setLiquidationAllowlistEnabled(bool).selector ||
    f.selector == sig:setAllowedLiquidator(address, bool).selector;

/// Functions only the owner may call
definition isOwnerFn(method f) returns bool =
    f.selector == sig:addRewardsDistributor(address).selector ||
    f.selector == sig:setPriceOracle(address).selector ||
    f.selector == sig:setMaxLoopsLimit(uint256).selector ||
    f.selector == sig:setPrimeToken(address).selector ||
    f.selector == sig:setDeviationBoundedOracle(address).selector ||
    f.selector == sig:setAccessControlManager(address).selector ||
    f.selector == sig:transferOwnership(address).selector ||
    f.selector == sig:renounceOwnership().selector;

/// Every function with a restricted caller. `initialize` is left out: the constructor disables initializers.
definition isAdminFn(method f) returns bool =
    isAclFn(f) || isOwnerFn(f) ||
    f.selector == sig:supportMarket(address).selector ||
    f.selector == sig:acceptOwnership().selector;

/// `initialize` always reverts on the implementation (the constructor disables initializers) and runs once on a
/// proxy at deploy, so rules that start from an arbitrary state leave it out
definition isInitialize(method f) returns bool = f.selector == sig:initialize(uint256, address).selector;

/* ---------- account helpers ---------- */

/// The account's first two list entries are distinct, as `membershipMatchesAssets` (ComptrollerPolicy.spec) proves
function requireDistinctAssets(address a) {
    require assetsLength(a) <= 2;
    if (assetsLength(a) == 2) {
        require assetAt(a, 0) != assetAt(a, 1);
    }
}

/// Whether `m` is one of the first two entries of `a`'s market list
function inAssets(address a, address m) returns bool {
    uint256 len = assetsLength(a);
    bool at0;
    bool at1;
    if (len > 0) { at0 = assetAt(a, 0) == m; } else { at0 = false; }
    if (len > 1) { at1 = assetAt(a, 1) == m; } else { at1 = false; }
    return at0 || at1;
}

/// Collateral value of `a` in market `m` at spot, as the snapshot computes it (`totalCollateral` term)
function spotCollateralOf(address m, address a) returns mathint {
    if (!marketListed(m)) {
        return 0;
    }
    mathint vTokenPrice = (vRateG[m] * spotPriceG[m]) / MANTISSA();
    return (vTokenPrice * vTokensG[m][a]) / MANTISSA();
}

/// Debt value of `a` in market `m` at spot (`borrows` term)
function spotDebtOf(address m, address a) returns mathint {
    if (!marketListed(m)) {
        return 0;
    }
    return (spotPriceG[m] * vBorrowsG[m][a]) / MANTISSA();
}

/// Collateral value `m` can clear without bad debt: collateral value / incentive (spoke `maxClearableDebt` term)
function clearableOf(address m, address a) returns mathint {
    if (!marketListed(m) || vTokensG[m][a] == 0 || incentiveFor(m) == 0) {
        return 0;
    }
    return (spotCollateralOf(m, a) * MANTISSA()) / incentiveFor(m);
}

function totalCollateralCVL(address a) returns mathint {
    uint256 len = assetsLength(a);
    mathint v0;
    mathint v1;
    if (len > 0) { v0 = spotCollateralOf(assetAt(a, 0), a); } else { v0 = 0; }
    if (len > 1) { v1 = spotCollateralOf(assetAt(a, 1), a); } else { v1 = 0; }
    return v0 + v1;
}

function totalDebtCVL(address a) returns mathint {
    uint256 len = assetsLength(a);
    mathint v0;
    mathint v1;
    if (len > 0) { v0 = spotDebtOf(assetAt(a, 0), a); } else { v0 = 0; }
    if (len > 1) { v1 = spotDebtOf(assetAt(a, 1), a); } else { v1 = 0; }
    return v0 + v1;
}

function totalClearableCVL(address a) returns mathint {
    uint256 len = assetsLength(a);
    mathint v0;
    mathint v1;
    if (len > 0) { v0 = clearableOf(assetAt(a, 0), a); } else { v0 = 0; }
    if (len > 1) { v1 = clearableOf(assetAt(a, 1), a); } else { v1 = 0; }
    return v0 + v1;
}

/// Whether the oracle update of any listed market of `a` fails (spot push, or the spoke protection state update)
function anyAssetUpdateFails(address a) returns bool {
    uint256 len = assetsLength(a);
    bool f0;
    bool f1;
    if (len > 0) { f0 = marketListed(assetAt(a, 0)) && priceUpdateRevertsG[assetAt(a, 0)]; } else { f0 = false; }
    if (len > 1) { f1 = marketListed(assetAt(a, 1)) && priceUpdateRevertsG[assetAt(a, 1)]; } else { f1 = false; }
    return f0 || f1;
}

/// Whether any reward distributor reverts when called
function anyDistributorReverts() returns bool {
    uint256 len = rewardsDistributorsLength();
    bool r0;
    bool r1;
    if (len > 0) { r0 = rewardRevertsG[rewardsDistributorAt(0)]; } else { r0 = false; }
    if (len > 1) { r1 = rewardRevertsG[rewardsDistributorAt(1)]; } else { r1 = false; }
    return r0 || r1;
}

/// Sets a ghost vToken balance, to compare a view before and after
function setVTokens(address m, address a, uint256 amount) {
    vTokensG[m][a] = amount;
}
