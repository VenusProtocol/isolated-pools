import "ComptrollerSetup.spec";

/*
 * Rewards are settled before a balance changes, on the Comptroller side, and what `addRewardsDistributor` checks.
 * `rewardsSettledG[market][account]` records a settlement by any reward contract in this call (ComptrollerSetup).
 * Every rule needs at least one reward contract in the pool; with none there is nothing to settle.
 * loop_iter 2: at most 2 reward contracts and 2 markets per account are checked.
 */

/// One reward contract or more, and no settlement recorded yet for this market and account
function settleSetup(address market, address account) {
    require rewardsDistributorsLength() >= 1;
    require !rewardsSettledG[market][account];
}

// ---------------------------------------------------------------- hooks a market calls before it changes a balance

rule mintSettlesMinter(env e, address vToken, address minter, uint256 amount) {
    settleSetup(vToken, minter);
    preMintHook(e, vToken, minter, amount);
    assert rewardsSettledG[vToken][minter];
}

rule redeemSettlesRedeemer(env e, address vToken, address redeemer, uint256 tokens) {
    settleSetup(vToken, redeemer);
    preRedeemHook(e, vToken, redeemer, tokens);
    assert rewardsSettledG[vToken][redeemer];
}

rule borrowSettlesBorrower(env e, address vToken, address borrower, uint256 amount) {
    settleSetup(vToken, borrower);
    preBorrowHook(e, vToken, borrower, amount);
    assert rewardsSettledG[vToken][borrower];
}

rule repaySettlesBorrower(env e, address vToken, address borrower) {
    settleSetup(vToken, borrower);
    preRepayHook(e, vToken, borrower);
    assert rewardsSettledG[vToken][borrower];
}

rule seizeSettlesBothSides(env e, address collateral, address seizer, address liquidator, address borrower) {
    settleSetup(collateral, borrower);
    require !rewardsSettledG[collateral][liquidator];
    preSeizeHook(e, collateral, seizer, liquidator, borrower);
    assert rewardsSettledG[collateral][borrower] && rewardsSettledG[collateral][liquidator];
}

rule transferSettlesBothSides(env e, address vToken, address src, address dst, uint256 tokens) {
    settleSetup(vToken, src);
    require !rewardsSettledG[vToken][dst];
    preTransferHook(e, vToken, src, dst, tokens);
    assert rewardsSettledG[vToken][src] && rewardsSettledG[vToken][dst];
}

/// Reachability of each hook with a reward contract in the pool
rule hooksSettleSatisfy(env e, method f, calldataarg args) filtered {
    f -> f.selector == sig:preMintHook(address, address, uint256).selector ||
        f.selector == sig:preRedeemHook(address, address, uint256).selector ||
        f.selector == sig:preBorrowHook(address, address, uint256).selector ||
        f.selector == sig:preRepayHook(address, address).selector ||
        f.selector == sig:preSeizeHook(address, address, address, address).selector ||
        f.selector == sig:preTransferHook(address, address, address, uint256).selector
} {
    require rewardsDistributorsLength() >= 1;
    f(e, args);
    satisfy true;
}

// ---------------------------------------------------------------- pool-level operations

rule healSettlesSatisfy(env e, address user) {
    require assetsLength(user) >= 1;
    address m = assetAt(user, 0);
    settleSetup(m, user);
    require vBorrowsG[m][user] != 0;
    healAccount(e, user);
    satisfy rewardsSettledG[m][user];
}

/// A batch liquidation repays through `preRepayHook` and seizes through `preSeizeHook`, so every market it touches
/// is settled for the borrower
rule liquidateAccountSettlesBorrower(env e, address borrower, ComptrollerStorage.LiquidationOrder[] orders) {
    require orders.length == 1;
    address borrowed = orders[0].vTokenBorrowed;
    address collateral = orders[0].vTokenCollateral;
    settleSetup(borrowed, borrower);
    require !rewardsSettledG[collateral][borrower];
    liquidateAccount(e, borrower, orders);
    assert rewardsSettledG[borrowed][borrower] && rewardsSettledG[collateral][borrower];
}

rule liquidateAccountSettlesSatisfy(env e, address borrower, ComptrollerStorage.LiquidationOrder[] orders) {
    require orders.length == 1;
    require rewardsDistributorsLength() >= 1;
    liquidateAccount(e, borrower, orders);
    satisfy true;
}

// ---------------------------------------------------------------- adding a reward contract

/// The comptroller a reward contract points to, and the clock mode of reward contracts and markets
persistent ghost mapping(address => address) distributorComptrollerG;
persistent ghost mapping(address => bool) distributorTimeBasedG;
persistent ghost mapping(address => bool) marketTimeBasedG;

/// A reward contract added to a pool with at least one market points to that pool. `addRewardsDistributor` calls
/// `initializeMarket` once per market, and that call reverts for a contract pointing to another pool (proven in
/// RewardsDistributor.spec, `comptrollerOnlyRejectsWrongCaller`).
rule addedDistributorPointsToPool(env e, address distributor) {
    require allMarketsLength() >= 1;
    // Safe: the revert proven by comptrollerOnlyRejectsWrongCaller, put into the `initializeMarket` summary
    require distributorComptrollerG[distributor] != currentContract => rewardRevertsG[distributor];
    addRewardsDistributor(e, distributor);
    assert distributorComptrollerG[distributor] == currentContract;
}

rule addedDistributorPointsToPoolSatisfy(env e, address distributor) {
    require allMarketsLength() >= 1;
    require distributorComptrollerG[distributor] != currentContract => rewardRevertsG[distributor];
    addRewardsDistributor(e, distributor);
    satisfy rewardsDistributorKnown(distributor);
}

rule addDistributorSatisfy(env e, address distributor) {
    addRewardsDistributor(e, distributor);
    satisfy rewardsDistributorKnown(distributor);
}
