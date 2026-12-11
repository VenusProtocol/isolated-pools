import "ComptrollerSetup.spec";

/*
 * Rewards are settled before a balance changes, on the Comptroller side, and what `addRewardsDistributor` checks.
 * For each reward contract in the pool's list, a hook must update the index of the side whose balance changes
 * (supply or borrow) and then settle the account on that side (ComptrollerSetup records both, per reward contract).
 * Every rule needs at least one reward contract in the pool; with none there is nothing to settle.
 * loop_iter 2: at most 2 reward contracts and 2 markets per account are checked.
 */

/// Whether every reward contract in the list settled `account` on the supply side of `market`, after updating
/// that market's supply index
function supplySettledByAll(address market, address account) returns bool {
    uint256 len = rewardsDistributorsLength();
    bool s0;
    bool s1;
    if (len > 0) { s0 = supplySettledG[rewardsDistributorAt(0)][market][account]; } else { s0 = true; }
    if (len > 1) { s1 = supplySettledG[rewardsDistributorAt(1)][market][account]; } else { s1 = true; }
    return s0 && s1;
}

/// The same on the borrow side
function borrowSettledByAll(address market, address account) returns bool {
    uint256 len = rewardsDistributorsLength();
    bool s0;
    bool s1;
    if (len > 0) { s0 = borrowSettledG[rewardsDistributorAt(0)][market][account]; } else { s0 = true; }
    if (len > 1) { s1 = borrowSettledG[rewardsDistributorAt(1)][market][account]; } else { s1 = true; }
    return s0 && s1;
}

/// Nothing indexed or settled yet in this call for `market` and `account`, by any reward contract in the list
function requireUnsettled(address market, address account) {
    uint256 len = rewardsDistributorsLength();
    if (len > 0) {
        address d0 = rewardsDistributorAt(0);
        require !supplyIndexedG[d0][market] && !borrowIndexedG[d0][market];
        require !supplySettledG[d0][market][account] && !borrowSettledG[d0][market][account];
    }
    if (len > 1) {
        address d1 = rewardsDistributorAt(1);
        require !supplyIndexedG[d1][market] && !borrowIndexedG[d1][market];
        require !supplySettledG[d1][market][account] && !borrowSettledG[d1][market][account];
    }
}

/// One or two reward contracts, and nothing indexed or settled yet for this market and account
function settleSetup(address market, address account) {
    require rewardsDistributorsLength() >= 1;
    require rewardsDistributorsLength() <= 2; // loop bound
    requireUnsettled(market, account);
}

// ---------------------------------------------------------------- hooks a market calls before it changes a balance

rule mintSettlesMinter(env e, address vToken, address minter, uint256 amount) {
    settleSetup(vToken, minter);
    preMintHook(e, vToken, minter, amount);
    assert supplySettledByAll(vToken, minter);
}

rule redeemSettlesRedeemer(env e, address vToken, address redeemer, uint256 tokens) {
    settleSetup(vToken, redeemer);
    preRedeemHook(e, vToken, redeemer, tokens);
    assert supplySettledByAll(vToken, redeemer);
}

rule borrowSettlesBorrower(env e, address vToken, address borrower, uint256 amount) {
    settleSetup(vToken, borrower);
    preBorrowHook(e, vToken, borrower, amount);
    assert borrowSettledByAll(vToken, borrower);
}

rule repaySettlesBorrower(env e, address vToken, address borrower) {
    settleSetup(vToken, borrower);
    preRepayHook(e, vToken, borrower);
    assert borrowSettledByAll(vToken, borrower);
}

rule seizeSettlesBothSides(env e, address collateral, address seizer, address liquidator, address borrower) {
    settleSetup(collateral, borrower);
    requireUnsettled(collateral, liquidator);
    preSeizeHook(e, collateral, seizer, liquidator, borrower);
    assert supplySettledByAll(collateral, borrower) && supplySettledByAll(collateral, liquidator);
}

rule transferSettlesBothSides(env e, address vToken, address src, address dst, uint256 tokens) {
    settleSetup(vToken, src);
    requireUnsettled(vToken, dst);
    preTransferHook(e, vToken, src, dst, tokens);
    assert supplySettledByAll(vToken, src) && supplySettledByAll(vToken, dst);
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

/// Two distinct reward contracts both settle, on the supply side for a mint and on the borrow side for a borrow
rule mintSettlesTwoDistributorsSatisfy(env e, address vToken, address minter, uint256 amount) {
    settleSetup(vToken, minter);
    require rewardsDistributorsLength() == 2 && rewardsDistributorAt(0) != rewardsDistributorAt(1);
    preMintHook(e, vToken, minter, amount);
    satisfy supplySettledG[rewardsDistributorAt(1)][vToken][minter];
}

rule borrowSettlesTwoDistributorsSatisfy(env e, address vToken, address borrower, uint256 amount) {
    settleSetup(vToken, borrower);
    require rewardsDistributorsLength() == 2 && rewardsDistributorAt(0) != rewardsDistributorAt(1);
    preBorrowHook(e, vToken, borrower, amount);
    satisfy borrowSettledG[rewardsDistributorAt(1)][vToken][borrower];
}

// ---------------------------------------------------------------- pool-level operations

rule healSettlesSatisfy(env e, address user) {
    require assetsLength(user) >= 1;
    address m = assetAt(user, 0);
    settleSetup(m, user);
    require vBorrowsG[m][user] != 0;
    healAccount(e, user);
    satisfy borrowSettledByAll(m, user);
}

/// A batch liquidation repays through `preRepayHook` and seizes through `preSeizeHook`, so every reward contract
/// settles the borrower on the borrow side of the borrowed market and the supply side of the collateral market
rule liquidateAccountSettlesBorrower(env e, address borrower, ComptrollerStorage.LiquidationOrder[] orders) {
    require orders.length == 1;
    address borrowed = orders[0].vTokenBorrowed;
    address collateral = orders[0].vTokenCollateral;
    settleSetup(borrowed, borrower);
    requireUnsettled(collateral, borrower);
    liquidateAccount(e, borrower, orders);
    assert borrowSettledByAll(borrowed, borrower) && supplySettledByAll(collateral, borrower);
}

rule liquidateAccountSettlesSatisfy(env e, address borrower, ComptrollerStorage.LiquidationOrder[] orders) {
    require orders.length == 1;
    address borrowed = orders[0].vTokenBorrowed;
    address collateral = orders[0].vTokenCollateral;
    settleSetup(borrowed, borrower);
    requireUnsettled(collateral, borrower);
    liquidateAccount(e, borrower, orders);
    satisfy borrowSettledByAll(borrowed, borrower) && supplySettledByAll(collateral, borrower);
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
