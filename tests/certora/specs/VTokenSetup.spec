import "OracleSummaries.spec";

/*
 * Shared setup for the specs that verify one market, `VTokenHarness` (develop `VToken`).
 *
 * Linked contracts (set in each conf):
 * - `underlying` is one of the token models in `helpers/TokenModels.sol`.
 * - `protocolShareReserve` is `ProtocolShareReserveModel`, whose `updateAssetsState` does nothing. The real one only
 *   reads the Comptroller, the pool registry and the asset balance and never calls the market back. The spec that
 *   checks the reserve never rejects the pool links the real `ProtocolShareReserve` instead.
 *
 * Summaries:
 * - Comptroller hooks (`pre*Hook` and `*Verify`): each may revert, read from `hookRevertsG`, and changes nothing in
 *   this market. The real hooks revert on a failed check instead of returning a code, and the `*Verify` hooks of
 *   the plain pool call Prime, which can revert. The hooks only read market views and write Comptroller, reward and
 *   Prime storage, so no hook writes this market. Each call is recorded in `hookCalledG`, and the
 *   arguments of each `pre*Hook` in the `hook*G` ghosts below.
 * - Seize amount (`liquidateCalculateSeizeTokens`): the Comptroller's own formula, written out below, over the oracle
 *   ghost prices. It reverts where the Comptroller does: a zero price, an overflow, a zero denominator.
 * - Liquidation incentive, delegate approvals, `isComptroller`: any value, from ghosts. These are Comptroller
 *   settings, not computed values.
 * - The rate model returns any borrow rate (ghost `borrowRateG`); `accrueInterest` itself enforces the cap.
 * - The Access Control Manager answers from `aclAllowedG[caller]`, so access rules see both outcomes. The signature
 *   string is not modelled: CVL cannot take a string, so `scripts/check_acl_strings.py` checks that each string
 *   names its own function.
 * - Any other unresolved call (another market: `accrueInterest`, `accrualBlockNumber`, `balanceOf`, `seize`) changes
 *   nothing this market or its underlying holds. Such a call cannot write this market's storage or move its tokens.
 */

methods {
    // Harness getters
    function accountTokensOf(address) external returns (uint256) envfree;
    function borrowPrincipalOf(address) external returns (uint256) envfree;
    function borrowInterestIndexOf(address) external returns (uint256) envfree;
    function notEntered() external returns (bool) envfree;
    function initialExchangeRate() external returns (uint256) envfree;
    function maxBorrowRate() external returns (uint256) envfree;
    function underlyingBalance() external returns (uint256) envfree;
    function underlyingBalanceOf(address) external returns (uint256) envfree;

    // Public storage and views
    function totalSupply() external returns (uint256) envfree;
    function totalBorrows() external returns (uint256) envfree;
    function totalReserves() external returns (uint256) envfree;
    function badDebt() external returns (uint256) envfree;
    function internalCash() external returns (uint256) envfree;
    function borrowIndex() external returns (uint256) envfree;
    function accrualBlockNumber() external returns (uint256) envfree;
    function reduceReservesBlockNumber() external returns (uint256) envfree;
    function reduceReservesBlockDelta() external returns (uint256) envfree;
    function reserveFactorMantissa() external returns (uint256) envfree;
    function protocolSeizeShareMantissa() external returns (uint256) envfree;
    function underlying() external returns (address) envfree;
    function comptroller() external returns (address) envfree;
    function interestRateModel() external returns (address) envfree;
    function protocolShareReserve() external returns (address) envfree;
    function shortfall() external returns (address) envfree;
    function owner() external returns (address) envfree;
    function pendingOwner() external returns (address) envfree;
    function accessControlManager() external returns (address) envfree;
    function isTimeBased() external returns (bool) envfree;
    function balanceOf(address) external returns (uint256) envfree;
    function allowance(address, address) external returns (uint256) envfree;
    function getCash() external returns (uint256) envfree;
    function exchangeRateStored() external returns (uint256) envfree;
    function borrowBalanceStored(address) external returns (uint256) envfree;

    // Comptroller hooks: may revert, change nothing in this market
    function _.preMintHook(address m, address minter, uint256 amount) external =>
        hookAccountAmountCVL(0, m, minter, amount) expect void;
    function _.preRedeemHook(address m, address redeemer, uint256 tokens) external =>
        hookAccountAmountCVL(1, m, redeemer, tokens) expect void;
    function _.preBorrowHook(address m, address borrower, uint256 amount) external =>
        hookAccountAmountCVL(2, m, borrower, amount) expect void;
    function _.preRepayHook(address m, address borrower) external => hookRepayCVL(m, borrower) expect void;
    function _.preLiquidateHook(address m, address collateral, address borrower, uint256 amount, bool skip) external =>
        hookLiquidateCVL(m, collateral, borrower, amount, skip) expect void;
    function _.preSeizeHook(address m, address seizer, address liquidator, address borrower) external =>
        hookSeizeCVL(m, seizer, liquidator, borrower) expect void;
    function _.preTransferHook(address m, address src, address dst, uint256 tokens) external =>
        hookTransferCVL(m, src, dst, tokens) expect void;
    function _.mintVerify(address, address, uint256, uint256) external => hookCVL(7) expect void;
    function _.redeemVerify(address, address, uint256, uint256) external => hookCVL(8) expect void;
    function _.borrowVerify(address, address, uint256) external => hookCVL(9) expect void;
    function _.repayBorrowVerify(address, address, address, uint256, uint256) external => hookCVL(10) expect void;
    function _.liquidateBorrowVerify(address, address, address, address, uint256, uint256) external => hookCVL(11) expect void;
    function _.seizeVerify(address, address, address, address, uint256) external => hookCVL(12) expect void;
    function _.transferVerify(address, address, address, uint256) external => hookCVL(13) expect void;

    // Comptroller views
    function _.liquidateCalculateSeizeTokens(address vTokenBorrowed, address vTokenCollateral, uint256 repayAmount) external =>
        seizeTokensCVL(vTokenBorrowed, vTokenCollateral, repayAmount) expect (uint256, uint256);
    function _.liquidationIncentiveMantissa() external => incentiveG[currentContract] expect uint256;
    function _.approvedDelegates(address user, address delegate) external => approvedDelegateG[user][delegate] expect bool;
    function _.isComptroller() external => isComptrollerG expect bool;

    // Rate model
    function _.getBorrowRate(uint256 cash, uint256 borrows, uint256 reserves, uint256 bad) external =>
        borrowRateG(cash, borrows, reserves, bad) expect uint256;
    function _.getSupplyRate(uint256 cash, uint256 borrows, uint256 reserves, uint256 factor, uint256 bad) external =>
        supplyRateG(cash, borrows, reserves, factor, bad) expect uint256;
    function _.isInterestRateModel() external => isRateModelG expect bool;

    // Access Control Manager
    function _.isAllowedToCall(address caller, string) external => aclAllowedG[caller] expect bool;

    // Anything else (another market) changes nothing in this market; see the header
    unresolved external in _._ => DISPATCH [] default NONDET;
}

/*
 * Hook ids, in the order of the summaries above:
 * 0 preMint, 1 preRedeem, 2 preBorrow, 3 preRepay, 4 preLiquidate, 5 preSeize, 6 preTransfer,
 * 7 mintVerify, 8 redeemVerify, 9 borrowVerify, 10 repayBorrowVerify, 11 liquidateBorrowVerify, 12 seizeVerify,
 * 13 transferVerify.
 */
persistent ghost mapping(uint8 => bool) hookRevertsG;
ghost mapping(uint8 => bool) hookCalledG;

function hookCVL(uint8 id) {
    if (hookRevertsG[id]) {
        revert("comptroller hook rejected");
    }
    hookCalledG[id] = true;
}

/// Arguments of the last call to each `pre*Hook` (ids 0-6), recorded after it passes. `hookMarketG` is the market
/// argument; `hookArg1G`, `hookArg2G`, `hookArg3G` are the address arguments after it, in order; `hookAmountG` is
/// the amount and `hookFlagG` the bool, where the hook has them.
ghost mapping(uint8 => address) hookMarketG;
ghost mapping(uint8 => address) hookArg1G;
ghost mapping(uint8 => address) hookArg2G;
ghost mapping(uint8 => address) hookArg3G;
ghost mapping(uint8 => uint256) hookAmountG;
ghost mapping(uint8 => bool) hookFlagG;

/// `preMintHook`, `preRedeemHook`, `preBorrowHook`: (market, account, amount)
function hookAccountAmountCVL(uint8 id, address market, address account, uint256 amount) {
    hookCVL(id);
    hookMarketG[id] = market;
    hookArg1G[id] = account;
    hookAmountG[id] = amount;
}

/// `preRepayHook`: (market, borrower), no amount
function hookRepayCVL(address market, address borrower) {
    hookCVL(3);
    hookMarketG[3] = market;
    hookArg1G[3] = borrower;
}

function hookLiquidateCVL(address market, address collateral, address borrower, uint256 amount, bool skip) {
    hookCVL(4);
    hookMarketG[4] = market;
    hookArg1G[4] = collateral;
    hookArg2G[4] = borrower;
    hookAmountG[4] = amount;
    hookFlagG[4] = skip;
}

function hookSeizeCVL(address market, address seizer, address liquidator, address borrower) {
    hookCVL(5);
    hookMarketG[5] = market;
    hookArg1G[5] = seizer;
    hookArg2G[5] = liquidator;
    hookArg3G[5] = borrower;
}

function hookTransferCVL(address market, address src, address dst, uint256 tokens) {
    hookCVL(6);
    hookMarketG[6] = market;
    hookArg1G[6] = src;
    hookArg2G[6] = dst;
    hookAmountG[6] = tokens;
}

/// Liquidation incentive per collateral market. The plain pool uses one value for every market; a spoke pool may
/// set one per market. `_seize` asks for the incentive of the market it runs in.
persistent ghost mapping(address => uint256) incentiveG;

/// Exchange rate of another market (the collateral in a liquidation of this market)
persistent ghost mapping(address => uint256) otherExchangeRateG;

/// Seize amount, as `Comptroller.liquidateCalculateSeizeTokens` and `SpokeComptroller.liquidateCalculateSeizeTokens`
/// compute it: repay * incentive * borrowedPrice / (collateralPrice * collateralExchangeRate), rounded down once.
function seizeTokensCVL(address vTokenBorrowed, address vTokenCollateral, uint256 repayAmount) returns (uint256, uint256) {
    uint256 priceBorrowed = spotPriceG[vTokenBorrowed];
    uint256 priceCollateral = spotPriceG[vTokenCollateral];
    if (priceBorrowed == 0 || priceCollateral == 0) {
        revert("price error");
    }
    uint256 rate = vTokenCollateral == currentContract ? exchangeRateStored() : otherExchangeRateG[vTokenCollateral];
    mathint numerator = repayAmount * incentiveG[vTokenCollateral] * priceBorrowed;
    mathint denominator = priceCollateral * rate;
    if (numerator > max_uint256 || denominator > max_uint256 || denominator == 0) {
        revert("seize math");
    }
    return (0, assert_uint256(numerator / denominator));
}

persistent ghost mapping(address => mapping(address => bool)) approvedDelegateG;
persistent ghost bool isComptrollerG;
persistent ghost bool isRateModelG;
persistent ghost borrowRateG(uint256, uint256, uint256, uint256) returns uint256;
persistent ghost supplyRateG(uint256, uint256, uint256, uint256, uint256) returns uint256;
persistent ghost mapping(address => bool) aclAllowedG;

/// Functions that hold the market's `nonReentrant` guard
definition isGuarded(method f) returns bool =
    f.selector == sig:transfer(address, uint256).selector ||
    f.selector == sig:transferFrom(address, address, uint256).selector ||
    f.selector == sig:totalBorrowsCurrent().selector ||
    f.selector == sig:borrowBalanceCurrent(address).selector ||
    f.selector == sig:mint(uint256).selector ||
    f.selector == sig:mintBehalf(address, uint256).selector ||
    f.selector == sig:redeem(uint256).selector ||
    f.selector == sig:redeemBehalf(address, uint256).selector ||
    f.selector == sig:redeemUnderlying(uint256).selector ||
    f.selector == sig:redeemUnderlyingBehalf(address, uint256).selector ||
    f.selector == sig:borrow(uint256).selector ||
    f.selector == sig:repayBorrow(uint256).selector ||
    f.selector == sig:repayBorrowBehalf(address, uint256).selector ||
    f.selector == sig:liquidateBorrow(address, uint256, address).selector ||
    f.selector == sig:setReserveFactor(uint256).selector ||
    f.selector == sig:reduceReserves(uint256).selector ||
    f.selector == sig:addReserves(uint256).selector ||
    f.selector == sig:healBorrow(address, address, uint256).selector ||
    f.selector == sig:forceLiquidateBorrow(address, address, uint256, address, bool).selector ||
    f.selector == sig:seize(address, address, uint256).selector ||
    f.selector == sig:syncCash().selector ||
    f.selector == sig:exchangeRateCurrent().selector;

/// The market is initialized: `initialize` sets `borrowIndex` to 1e18 and it never goes down (proved in
/// VTokenAccounting.spec). An uninitialized market is never listed, so the real Comptroller rejects every action on it.
function requireInitialized() {
    require borrowIndex() >= 10^18;
}

/// Start state for rules about one action: interest is already accrued in this block, so the action does not
/// accrue first. Accrual is proved in its own rules. Every BNB Chain market counts time in blocks.
function requireAccrued(env e) {
    require !isTimeBased();
    require accrualBlockNumber() == e.block.number;
}
