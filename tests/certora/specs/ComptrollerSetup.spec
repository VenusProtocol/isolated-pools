import "OracleSummaries.spec";

/*
 * Shared setup for the Comptroller specs. `currentContract` is `ComptrollerHarness` (develop `Comptroller`) or
 * `SpokeComptrollerHarness` (develop `SpokeComptroller`). Both harnesses have the same getters, so one spec runs on
 * both; functions only one of them has are marked `optional`.
 *
 * Markets are not linked: each market is an address, and its state is a set of ghosts below.
 * - Views (`getAccountSnapshot`, `balanceOf`, `borrowBalanceStored`, totals, `exchangeRateStored`, `comptroller`,
 *   `isVToken`): read the ghosts. Any starting value, so every reachable market state is covered.
 * - Calls that change a market (`accrueInterest`, `seize`, `healBorrow`, `forceLiquidateBorrow`) apply the effect the
 *   VToken specs prove for that function, and call back into this Comptroller with the same hooks, in the same
 *   order, as `VToken.sol` does. So a pause, an allowlist or a reward update on a callback path is still checked.
 *   A `getAccountSnapshot` read made before the market was accrued in this call is recorded.
 *   The seize amount comes from this Comptroller's own `liquidateCalculateSeizeTokens`.
 *   Each may also revert, read from `marketRevertsG`, for the failures the ghosts do not model: an underlying
 *   transfer that fails, the protocol share reserve, internal cash running short.
 *   The underlying moves the exact amount asked (standard token); other token models are covered by the VToken specs.
 * - Prime `accrueInterestAndUpdateScore` (plain pool only): may revert, read from `primeRevertsG`; changes no
 *   Comptroller storage.
 * - RewardsDistributor hooks: may revert, read from `rewardRevertsG`. Index updates are recorded per distributor,
 *   market and side; a settlement is recorded per distributor, market, account and side, only once that side's index
 *   was updated in this call. So rules can check each distributor settled the right side before a balance changed.
 *   `initializeMarket` records nothing. They change no Comptroller storage.
 * - Access Control Manager: `aclAllowedG[caller]`. The signature string is not modelled: CVL cannot take a string, so
 *   `scripts/check_acl_strings.py` checks that each string names its own function.
 * - Oracle: see `OracleSummaries.spec`.
 */

methods {
    // Harness getters, same names on both harnesses
    function marketListed(address) external returns (bool) envfree;
    function marketCF(address) external returns (uint256) envfree;
    function marketLT(address) external returns (uint256) envfree;
    function membership(address, address) external returns (bool) envfree;
    function assetsLength(address) external returns (uint256) envfree;
    function assetAt(address, uint256) external returns (address) envfree;
    function allMarketsLength() external returns (uint256) envfree;
    function marketAt(uint256) external returns (address) envfree;
    function actionPausedFlag(address, uint8) external returns (bool) envfree;
    function rewardsDistributorsLength() external returns (uint256) envfree;
    function rewardsDistributorAt(uint256) external returns (address) envfree;
    function rewardsDistributorKnown(address) external returns (bool) envfree;
    function incentiveFor(address) external returns (uint256) envfree;

    // Public storage, both pools
    function oracle() external returns (address) envfree;
    function closeFactorMantissa() external returns (uint256) envfree;
    function minLiquidatableCollateral() external returns (uint256) envfree;
    function borrowCaps(address) external returns (uint256) envfree;
    function supplyCaps(address) external returns (uint256) envfree;
    function isForcedLiquidationEnabled(address) external returns (bool) envfree;
    function approvedDelegates(address, address) external returns (bool) envfree;
    function maxLoopsLimit() external returns (uint256) envfree;
    function owner() external returns (address) envfree;
    function pendingOwner() external returns (address) envfree;
    function poolRegistry() external returns (address) envfree;
    function accessControlManager() external returns (address) envfree;

    // Plain pool only
    function prime() external returns (address) envfree optional;

    // Spoke pool only
    function isSupplyAllowlistEnabled(address) external returns (bool) envfree optional;
    function isAllowedSupplier(address, address) external returns (bool) envfree optional;
    function isLiquidationAllowlistEnabled() external returns (bool) envfree optional;
    function isAllowedLiquidator(address) external returns (bool) envfree optional;
    function liquidationIncentives(address) external returns (uint256) envfree optional;
    function deviationBoundedOracle() external returns (address) envfree optional;
    function effectiveLiquidationIncentive(address) external returns (uint256) envfree optional;

    // Market views
    function _.getAccountSnapshot(address account) external =>
        snapshotCVL(calledContract, account) expect (uint256, uint256, uint256, uint256);
    function _.balanceOf(address account) external => vTokensG[calledContract][account] expect uint256;
    function _.borrowBalanceStored(address account) external => vBorrowsG[calledContract][account] expect uint256;
    function _.totalSupply() external => vTotalSupplyG[calledContract] expect uint256;
    function _.totalBorrows() external => vTotalBorrowsG[calledContract] expect uint256;
    function _.badDebt() external => vBadDebtG[calledContract] expect uint256;
    function _.exchangeRateStored() external => vRateG[calledContract] expect uint256;
    function _.borrowIndex() external => vBorrowIndexG[calledContract] expect uint256;
    function _.comptroller() external => vComptrollerG[calledContract] expect address;
    function _.isVToken() external => vIsVTokenG[calledContract] expect bool;
    function _.underlying() external => vUnderlyingG[calledContract] expect address;

    // Market calls that change state
    function _.accrueInterest() external => accrueCVL(calledContract) expect uint256;
    function _.seize(address liquidator, address borrower, uint256 tokens) external =>
        seizeCVL(calledContract, currentContract, liquidator, borrower, tokens) expect void;
    function _.healBorrow(address payer, address borrower, uint256 repayAmount) external =>
        healBorrowCVL(calledContract, payer, borrower, repayAmount) expect void;
    function _.forceLiquidateBorrow(address liquidator, address borrower, uint256 repayAmount, address collateral, bool skip) external =>
        forceLiquidateCVL(calledContract, liquidator, borrower, repayAmount, collateral, skip) expect void;

    // Prime
    function _.accrueInterestAndUpdateScore(address user, address market) external => primeCVL(user, market) expect void;

    // RewardsDistributor
    function _.updateRewardTokenSupplyIndex(address market) external =>
        rewardSupplyIndexCVL(calledContract, market) expect void;
    function _.updateRewardTokenBorrowIndex(address market, ExponentialNoError.Exp) external =>
        rewardBorrowIndexCVL(calledContract, market) expect void;
    function _.distributeSupplierRewardToken(address market, address account) external =>
        rewardSupplySettleCVL(calledContract, market, account) expect void;
    function _.distributeBorrowerRewardToken(address market, address account, ExponentialNoError.Exp) external =>
        rewardBorrowSettleCVL(calledContract, market, account) expect void;
    function _.initializeMarket(address market) external => rewardInitCVL(calledContract) expect void;
    function _.rewardToken() external => rewardTokenG[calledContract] expect address;
    function _.rewardTokenSupplySpeeds(address market) external => rewardSpeedG[calledContract][market] expect uint256;
    function _.rewardTokenBorrowSpeeds(address market) external => rewardSpeedG[calledContract][market] expect uint256;

    // Access Control Manager
    function _.isAllowedToCall(address caller, string) external => aclAllowedG[caller] expect bool;
}

persistent ghost mapping(address => bool) aclAllowedG;

// ---------------------------------------------------------------- market state

/// vToken balance and stored borrow balance, per market and account
ghost mapping(address => mapping(address => uint256)) vTokensG;
ghost mapping(address => mapping(address => uint256)) vBorrowsG;

ghost mapping(address => uint256) vTotalSupplyG;
ghost mapping(address => uint256) vTotalBorrowsG;
ghost mapping(address => uint256) vBadDebtG;
ghost mapping(address => uint256) vRateG;
ghost mapping(address => uint256) vBorrowIndexG;
/// Share of seized vTokens kept by the protocol, per market (`protocolSeizeShareMantissa`)
ghost mapping(address => uint256) vSeizeShareG;
persistent ghost mapping(address => address) vComptrollerG;
persistent ghost mapping(address => bool) vIsVTokenG;
persistent ghost mapping(address => address) vUnderlyingG;

/// Whether a state changing call on a market fails for a reason the ghosts do not model (see the header)
persistent ghost mapping(address => bool) marketRevertsG;

/// What the market calls did in this call: accrual, the amount a heal repaid, the vTokens seized from a borrower
ghost mapping(address => bool) accruedG;
/// Markets whose account snapshot was read before the market was accrued in this call. Only recorded.
ghost mapping(address => bool) snapshotReadBeforeAccrueG;
ghost mapping(address => mapping(address => mathint)) healRepaidG;
ghost mapping(address => mapping(address => mathint)) seizedFromG;

function snapshotCVL(address market, address account) returns (uint256, uint256, uint256, uint256) {
    if (!accruedG[market]) {
        snapshotReadBeforeAccrueG[market] = true;
    }
    return (0, vTokensG[market][account], vBorrowsG[market][account], vRateG[market]);
}

/// `VToken.accrueInterest`. The ghost balances stand for the values after accrual; accrual is proved in the VToken specs.
function accrueCVL(address market) returns uint256 {
    if (marketRevertsG[market]) {
        revert("accrue failed");
    }
    accruedG[market] = true;
    return 0;
}

/// Caller of a hook from a market: the market itself, sending no value
function marketEnv(env e, address market) {
    require e.msg.sender == market;
    require e.msg.value == 0;
}

/// `VToken.seize` and `VToken._seize`: `seizer` is the contract that asked for the seize
function seizeCVL(address collateral, address seizer, address liquidator, address borrower, uint256 tokens) {
    env eHook;
    marketEnv(eHook, collateral);
    preSeizeHook(eHook, collateral, seizer, liquidator, borrower);

    if (borrower == liquidator) {
        revert("seize from self");
    }
    if (marketRevertsG[collateral]) {
        revert("seize failed");
    }
    // protocolSeizeTokens = mul_(tokens, share) then div_(…, incentive), as in VToken._seize
    mathint numerator = (tokens * vSeizeShareG[collateral]) / 10^18;
    uint256 incentive = incentiveFor(collateral);
    if (tokens * vSeizeShareG[collateral] > max_uint256 || numerator * 10^18 > max_uint256 || incentive == 0) {
        revert("seize math");
    }
    mathint protocolTokens = (numerator * 10^18) / incentive;
    if (protocolTokens > tokens || vTokensG[collateral][borrower] < tokens || vTotalSupplyG[collateral] < protocolTokens) {
        revert("seize underflow");
    }
    mathint liquidatorTokens = tokens - protocolTokens;
    if (vTokensG[collateral][liquidator] + liquidatorTokens > max_uint256) {
        revert("seize overflow");
    }
    // The protocol's cut burns `protocolTokens` and sends out `rate * protocolTokens / 1e18` rounded down, so the
    // rate can rise by that rounding but not fall: rate' * left <= rate * left + supply + 1e18, `left` the supply
    // after the burn. With no supply left no account holds the token, so the rate moves no balance and is kept.
    mathint left = vTotalSupplyG[collateral] - protocolTokens;
    if (left > 0) {
        uint256 newRate;
        require newRate >= vRateG[collateral];
        require newRate * left <= vRateG[collateral] * left + vTotalSupplyG[collateral] + 10^18;
        vRateG[collateral] = newRate;
    }
    vTokensG[collateral][borrower] = assert_uint256(vTokensG[collateral][borrower] - tokens);
    vTokensG[collateral][liquidator] = assert_uint256(vTokensG[collateral][liquidator] + liquidatorTokens);
    vTotalSupplyG[collateral] = assert_uint256(left);
    seizedFromG[collateral][borrower] = seizedFromG[collateral][borrower] + tokens;

    seizeVerify(eHook, collateral, seizer, liquidator, borrower, tokens);
}

/// `VToken.healBorrow`: repays `repayAmount` and moves the rest of the debt into bad debt
function healBorrowCVL(address market, address payer, address borrower, uint256 repayAmount) {
    if (repayAmount != 0) {
        env eHook;
        marketEnv(eHook, market);
        preRepayHook(eHook, market, borrower);
    }
    if (vComptrollerG[market] != currentContract) {
        revert("heal: not the comptroller");
    }
    if (marketRevertsG[market]) {
        revert("heal failed");
    }
    uint256 prev = vBorrowsG[market][borrower];
    if (repayAmount > prev || vTotalBorrowsG[market] < prev || vBadDebtG[market] + (prev - repayAmount) > max_uint256) {
        revert("heal math");
    }
    vTotalBorrowsG[market] = assert_uint256(vTotalBorrowsG[market] - prev);
    vBadDebtG[market] = assert_uint256(vBadDebtG[market] + (prev - repayAmount));
    vBorrowsG[market][borrower] = 0;
    healRepaidG[market][borrower] = healRepaidG[market][borrower] + repayAmount;
}

/// `VToken.forceLiquidateBorrow` on market `borrowed`, as `VToken._liquidateBorrow` and `_liquidateBorrowFresh` run it
function forceLiquidateCVL(address borrowed, address liquidator, address borrower, uint256 repayAmount, address collateral, bool skip) {
    if (vComptrollerG[borrowed] != currentContract) {
        revert("liquidate: not the comptroller");
    }
    uint256 ignored1 = accrueCVL(borrowed);
    uint256 ignored2 = accrueCVL(collateral);

    env eHook;
    marketEnv(eHook, borrowed);
    preLiquidateHook(eHook, borrowed, collateral, borrower, repayAmount, skip);

    if (borrower == liquidator || repayAmount == 0 || repayAmount == max_uint256) {
        revert("liquidate: bad arguments");
    }

    // `_repayBorrowFresh`: repays at most the whole debt
    preRepayHook(eHook, borrowed, borrower);
    if (marketRevertsG[borrowed]) {
        revert("repay failed");
    }
    uint256 prev = vBorrowsG[borrowed][borrower];
    uint256 actualRepay = repayAmount >= prev ? prev : repayAmount;
    if (vTotalBorrowsG[borrowed] < actualRepay) {
        revert("repay underflow");
    }
    vBorrowsG[borrowed][borrower] = assert_uint256(prev - actualRepay);
    vTotalBorrowsG[borrowed] = assert_uint256(vTotalBorrowsG[borrowed] - actualRepay);
    repayBorrowVerify(eHook, borrowed, liquidator, borrower, actualRepay, vBorrowIndexG[borrowed]);

    env eView;
    require eView.msg.value == 0;
    uint256 err;
    uint256 seizeTokens;
    err, seizeTokens = liquidateCalculateSeizeTokens(eView, borrowed, collateral, actualRepay);
    if (vTokensG[collateral][borrower] < seizeTokens) {
        revert("seize too much");
    }
    seizeCVL(collateral, borrowed, liquidator, borrower, seizeTokens);

    liquidateBorrowVerify(eHook, borrowed, collateral, liquidator, borrower, actualRepay, seizeTokens);
}

// ---------------------------------------------------------------- Prime and rewards

persistent ghost primeRevertsG(address, address) returns bool;
ghost mapping(address => mapping(address => bool)) primeUpdatedG;

function primeCVL(address user, address market) {
    if (primeRevertsG(user, market)) {
        revert("prime failed");
    }
    primeUpdatedG[user][market] = true;
}

persistent ghost mapping(address => bool) rewardRevertsG;
persistent ghost mapping(address => address) rewardTokenG;
persistent ghost mapping(address => mapping(address => uint256)) rewardSpeedG;
/// Per distributor and market: the supply or borrow index was updated in this call
ghost mapping(address => mapping(address => bool)) supplyIndexedG;
ghost mapping(address => mapping(address => bool)) borrowIndexedG;
/// Per distributor, market and account: settled on the supply or borrow side, after that side's index update
ghost mapping(address => mapping(address => mapping(address => bool))) supplySettledG;
ghost mapping(address => mapping(address => mapping(address => bool))) borrowSettledG;

function rewardRevertCVL(address distributor) {
    if (rewardRevertsG[distributor]) {
        revert("reward call failed");
    }
}

function rewardSupplyIndexCVL(address distributor, address market) {
    rewardRevertCVL(distributor);
    supplyIndexedG[distributor][market] = true;
}

function rewardBorrowIndexCVL(address distributor, address market) {
    rewardRevertCVL(distributor);
    borrowIndexedG[distributor][market] = true;
}

function rewardSupplySettleCVL(address distributor, address market, address account) {
    rewardRevertCVL(distributor);
    if (supplyIndexedG[distributor][market]) {
        supplySettledG[distributor][market][account] = true;
    }
}

function rewardBorrowSettleCVL(address distributor, address market, address account) {
    rewardRevertCVL(distributor);
    if (borrowIndexedG[distributor][market]) {
        borrowSettledG[distributor][market][account] = true;
    }
}

/// `initializeMarket` sets a new market's indexes to their start values; it is not an update before a settlement
function rewardInitCVL(address distributor) {
    rewardRevertCVL(distributor);
}
