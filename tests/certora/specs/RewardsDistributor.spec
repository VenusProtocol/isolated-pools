import "RewardsDistributorSetup.spec";

/*
 * RewardsDistributor: reward indexes, how much is handed out per time unit, claims and who may change rewards.
 * The rules hold in both clock modes (`isTimeBased` is any value); the `*Of` getters read the mode in use.
 */

// ---------------------------------------------------------------- reward indexes

/// The supply and borrow reward indexes of a market never go down
rule rewardIndexesNeverDecrease(env e, method f, calldataarg args, address m) filtered { f -> !f.isView } {
    uint256 s0 = supplyIndexOf(m);
    uint256 b0 = borrowIndexOf(m);
    f(e, args);
    assert supplyIndexOf(m) >= s0 && borrowIndexOf(m) >= b0;
}

rule rewardIndexesGrowSatisfy(env e, address m) {
    uint256 s0 = supplyIndexOf(m);
    updateRewardTokenSupplyIndex(e, m);
    satisfy supplyIndexOf(m) > s0;
}

/// Each contract keeps one index per market, in its own clock mode: the state of the other mode never changes
rule onlyActiveClockStateChanges(env e, method f, calldataarg args, address m) filtered { f -> !f.isView } {
    uint224 bsI; uint32 bsC; uint32 bsE;
    uint224 bbI; uint32 bbC; uint32 bbE;
    uint224 tsI; uint256 tsC; uint256 tsE;
    uint224 tbI; uint256 tbC; uint256 tbE;
    bsI, bsC, bsE = rewardTokenSupplyState(m);
    bbI, bbC, bbE = rewardTokenBorrowState(m);
    tsI, tsC, tsE = rewardTokenSupplyStateTimeBased(m);
    tbI, tbC, tbE = rewardTokenBorrowStateTimeBased(m);
    f(e, args);
    uint224 bsI1; uint32 bsC1; uint32 bsE1;
    uint224 bbI1; uint32 bbC1; uint32 bbE1;
    uint224 tsI1; uint256 tsC1; uint256 tsE1;
    uint224 tbI1; uint256 tbC1; uint256 tbE1;
    bsI1, bsC1, bsE1 = rewardTokenSupplyState(m);
    bbI1, bbC1, bbE1 = rewardTokenBorrowState(m);
    tsI1, tsC1, tsE1 = rewardTokenSupplyStateTimeBased(m);
    tbI1, tbC1, tbE1 = rewardTokenBorrowStateTimeBased(m);
    assert isTimeBased() => (bsI1 == bsI && bsC1 == bsC && bsE1 == bsE && bbI1 == bbI && bbC1 == bbC && bbE1 == bbE);
    assert !isTimeBased() => (tsI1 == tsI && tsC1 == tsC && tsE1 == tsE && tbI1 == tbI && tbC1 == tbC && tbE1 == tbE);
}

rule activeClockStateChangesSatisfy(env e, address m) {
    uint256 c0 = supplyClockOf(m);
    updateRewardTokenSupplyIndex(e, m);
    satisfy supplyClockOf(m) != c0;
}

/// Once a market's index has reached its end date, no call moves that index again. An index of 0 is a market not
/// yet initialized: `initializeMarket` sets it to the initial index, which pays nobody.
rule noRewardsAfterEndDate(env e, method f, calldataarg args, address m) filtered { f -> !f.isView } {
    clockSane(e, m);
    uint256 s0 = supplyIndexOf(m);
    uint256 b0 = borrowIndexOf(m);
    bool supplyEnded = s0 != 0 && supplyEndOf(m) != 0 && supplyClockOf(m) >= supplyEndOf(m);
    bool borrowEnded = b0 != 0 && borrowEndOf(m) != 0 && borrowClockOf(m) >= borrowEndOf(m);
    f(e, args);
    assert supplyEnded => supplyIndexOf(m) == s0;
    assert borrowEnded => borrowIndexOf(m) == b0;
}

rule noRewardsAfterEndDateSatisfy(env e, address m) {
    clockSane(e, m);
    require supplyEndOf(m) != 0 && supplyClockOf(m) >= supplyEndOf(m) && nowOf(e) > to_mathint(supplyEndOf(m));
    updateRewardTokenSupplyIndex(e, m);
    satisfy true;
}

// ---------------------------------------------------------------- amount handed out per time unit

/// The supply index grows by speed x time x 1e36 / total supply (rounded down), with time counted only up to the
/// end date. So the rewards all suppliers earn in one step are at most speed x time.
rule supplyIndexGrowsBySpeedTimesTime(env e, address m) {
    clockSane(e, m);
    uint256 index0 = supplyIndexOf(m);
    uint256 clock0 = supplyClockOf(m);
    uint256 end = supplyEndOf(m);
    uint256 speed = rewardTokenSupplySpeeds(m);
    uint256 supply = vTotalSupplyG[m];
    mathint now = nowOf(e);
    updateRewardTokenSupplyIndex(e, m);
    mathint capped = (end > 0 && now > to_mathint(end)) ? to_mathint(end) : now;
    mathint delta = capped - clock0;
    mathint grown = (delta > 0 && speed > 0 && supply > 0) ? (delta * speed * DOUBLE()) / supply : 0;
    assert to_mathint(supplyIndexOf(m)) == index0 + grown;
    assert to_mathint(supplyClockOf(m)) == (delta > 0 ? capped : to_mathint(clock0));
    assert (supplyIndexOf(m) - index0) * supply <= speed * delta * DOUBLE();
}

rule supplyIndexGrowsSatisfy(env e, address m) {
    uint256 index0 = supplyIndexOf(m);
    require supplyEndOf(m) != 0 && nowOf(e) > to_mathint(supplyEndOf(m));
    updateRewardTokenSupplyIndex(e, m);
    satisfy supplyIndexOf(m) > index0;
}

/// The borrow index grows by speed x time x 1e36 / (total borrows / market borrow index), time capped at the end date
rule borrowIndexGrowsBySpeedTimesTime(env e, address m, ExponentialNoError.Exp marketBorrowIndex) {
    clockSane(e, m);
    uint256 index0 = borrowIndexOf(m);
    uint256 clock0 = borrowClockOf(m);
    uint256 end = borrowEndOf(m);
    uint256 speed = rewardTokenBorrowSpeeds(m);
    // A zero index makes the code divide by zero and revert, which only happens when the index grows
    mathint amount = marketBorrowIndex.mantissa > 0 ? (vTotalBorrowsG[m] * EXP()) / marketBorrowIndex.mantissa : 0;
    mathint now = nowOf(e);
    updateRewardTokenBorrowIndex(e, m, marketBorrowIndex);
    mathint capped = (end > 0 && now > to_mathint(end)) ? to_mathint(end) : now;
    mathint delta = capped - clock0;
    mathint grown = (delta > 0 && speed > 0 && amount > 0) ? (delta * speed * DOUBLE()) / amount : 0;
    assert to_mathint(borrowIndexOf(m)) == index0 + grown;
    assert to_mathint(borrowClockOf(m)) == (delta > 0 ? capped : to_mathint(clock0));
    assert (borrowIndexOf(m) - index0) * amount <= speed * delta * DOUBLE();
}

rule borrowIndexGrowsSatisfy(env e, address m, ExponentialNoError.Exp marketBorrowIndex) {
    uint256 index0 = borrowIndexOf(m);
    updateRewardTokenBorrowIndex(e, m, marketBorrowIndex);
    satisfy borrowIndexOf(m) > index0;
}

/// A supplier is credited balance x (market index - own index) / 1e36, and the own index catches up. Summed over all
/// suppliers this is at most total supply x index growth, which the rule above bounds by speed x time.
rule supplierCreditMatchesIndex(env e, address m, address supplier) {
    uint256 index = supplyIndexOf(m);
    uint256 userIndex0 = rewardTokenSupplierIndex(m, supplier);
    uint256 accrued0 = rewardTokenAccrued(supplier);
    uint256 balance = tokenBalanceG[m][supplier];
    distributeSupplierRewardToken(e, m, supplier);
    mathint start = (userIndex0 == 0 && to_mathint(index) >= DOUBLE()) ? DOUBLE() : to_mathint(userIndex0);
    assert to_mathint(rewardTokenAccrued(supplier)) == accrued0 + (balance * (index - start)) / DOUBLE();
    assert rewardTokenSupplierIndex(m, supplier) == index;
}

rule supplierCreditSatisfy(env e, address m, address supplier) {
    uint256 accrued0 = rewardTokenAccrued(supplier);
    distributeSupplierRewardToken(e, m, supplier);
    satisfy rewardTokenAccrued(supplier) > accrued0;
}

/// A contributor accrues exactly speed x time since the last update. Contributor rewards have no end date.
rule contributorAccruesSpeedTimesTime(env e, address contributor) {
    uint256 speed = rewardTokenContributorSpeeds(contributor);
    uint256 last = lastContributorBlock(contributor);
    uint256 accrued0 = rewardTokenAccrued(contributor);
    mathint now = nowOf(e);
    updateContributorRewards(e, contributor);
    mathint delta = now - last;
    assert to_mathint(rewardTokenAccrued(contributor)) == accrued0 + ((delta > 0 && speed > 0) ? delta * speed : 0);
}

rule contributorAccruesSatisfy(env e, address contributor) {
    uint256 accrued0 = rewardTokenAccrued(contributor);
    updateContributorRewards(e, contributor);
    satisfy rewardTokenAccrued(contributor) > accrued0;
}

// ---------------------------------------------------------------- claims

/// What a one-market claim owes the holder: the old accrual plus what this claim credits on both sides
function earnedByClaim(address m, address holder, uint256 accrued0, uint256 supplierIndex0, uint256 borrowerIndex0,
    uint256 supplyBalance, uint256 borrowBalance, uint256 marketBorrowIndex) returns mathint {
    uint256 sIdx = supplyIndexOf(m);
    uint256 bIdx = borrowIndexOf(m);
    mathint startS = (supplierIndex0 == 0 && to_mathint(sIdx) >= DOUBLE()) ? DOUBLE() : to_mathint(supplierIndex0);
    mathint startB = (borrowerIndex0 == 0 && to_mathint(bIdx) >= DOUBLE()) ? DOUBLE() : to_mathint(borrowerIndex0);
    mathint creditS = (supplyBalance * (sIdx - startS)) / DOUBLE();
    mathint borrowAmount = (borrowBalance * EXP()) / marketBorrowIndex;
    mathint creditB = borrowAmount != 0 ? (borrowAmount * (bIdx - startB)) / DOUBLE() : 0;
    return accrued0 + creditS + creditB;
}

/// A claim pays exactly what the holder earned, all of it or nothing. It pays whenever the contract holds enough;
/// nothing about the holder's account health is checked. What is not paid stays accrued.
rule claimPaysAllOrNothing(env e, address holder, address[] vTokens) {
    require vTokens.length == 1;
    address m = vTokens[0];
    address rt = rewardToken();
    // Bound: the reward token is not the market's vToken, and a holder is not this contract
    require rt != m && holder != currentContract;
    require sentG[rt][holder] == 0;
    uint256 available = tokenBalanceG[rt][currentContract];
    uint256 accrued0 = rewardTokenAccrued(holder);
    uint256 sUser0 = rewardTokenSupplierIndex(m, holder);
    uint256 bUser0 = rewardTokenBorrowerIndex(m, holder);
    uint256 supplyBalance = tokenBalanceG[m][holder];
    uint256 borrowBalance = vBorrowsG[m][holder];
    uint256 mbi = vBorrowIndexG[m];

    claimRewardToken(e, holder, vTokens);

    mathint earned = earnedByClaim(m, holder, accrued0, sUser0, bUser0, supplyBalance, borrowBalance, mbi);
    bool pays = earned > 0 && earned <= to_mathint(available);
    assert pays => sentG[rt][holder] == earned && rewardTokenAccrued(holder) == 0;
    assert !pays => sentG[rt][holder] == 0 && to_mathint(rewardTokenAccrued(holder)) == earned;
}

rule claimPaysSatisfy(env e, address holder, address[] vTokens) {
    address rt = rewardToken();
    require sentG[rt][holder] == 0;
    claimRewardToken(e, holder, vTokens);
    satisfy sentG[rt][holder] > 0;
}

rule claimKeepsAccrualSatisfy(env e, address holder, address[] vTokens) {
    address rt = rewardToken();
    require sentG[rt][holder] == 0;
    claimRewardToken(e, holder, vTokens);
    satisfy sentG[rt][holder] == 0 && rewardTokenAccrued(holder) > 0;
}

// ---------------------------------------------------------------- who may change rewards

definition isComptrollerOnly(method f) returns bool =
    f.selector == sig:initializeMarket(address).selector ||
    f.selector == sig:distributeBorrowerRewardToken(address, address, ExponentialNoError.Exp).selector ||
    f.selector == sig:updateRewardTokenSupplyIndex(address).selector ||
    f.selector == sig:updateRewardTokenBorrowIndex(address, ExponentialNoError.Exp).selector ||
    f.selector == sig:distributeSupplierRewardToken(address, address).selector;

definition isOwnerOnly(method f) returns bool =
    f.selector == sig:grantRewardToken(address, uint256).selector ||
    f.selector == sig:setContributorRewardTokenSpeed(address, uint256).selector ||
    f.selector == sig:setMaxLoopsLimit(uint256).selector ||
    f.selector == sig:setAccessControlManager(address).selector ||
    f.selector == sig:transferOwnership(address).selector ||
    f.selector == sig:renounceOwnership().selector;

definition isAclGated(method f) returns bool =
    f.selector == sig:setRewardTokenSpeeds(address[], uint256[], uint256[]).selector ||
    f.selector == sig:setLastRewardingBlocks(address[], uint32[], uint32[]).selector ||
    f.selector == sig:setLastRewardingBlockTimestamps(address[], uint256[], uint256[]).selector;

definition isClaim(method f) returns bool =
    f.selector == sig:claimRewardToken(address).selector ||
    f.selector == sig:claimRewardToken(address, address[]).selector;

/// Bound: the deploying proxy runs `initialize` once, before any other call
definition notInitializer(method f) returns bool =
    f.selector != sig:initialize(address, address, uint256, address).selector;

/// The flywheel hooks, including `initializeMarket`, revert for any caller but the comptroller this contract points
/// to. So a reward contract added to a pool with at least one market must point to that pool.
rule comptrollerOnlyRejectsWrongCaller(env e, method f, calldataarg args) filtered { f -> isComptrollerOnly(f) } {
    require e.msg.sender != comptrollerAddress();
    f@withrevert(e, args);
    assert lastReverted;
}

rule comptrollerOnlySatisfy(env e, method f, calldataarg args) filtered { f -> isComptrollerOnly(f) } {
    require e.msg.sender == comptrollerAddress();
    f(e, args);
    satisfy true;
}

rule ownerOnlyRejectsWrongCaller(env e, method f, calldataarg args) filtered { f -> isOwnerOnly(f) } {
    require e.msg.sender != owner();
    f@withrevert(e, args);
    assert lastReverted;
}

rule ownerOnlySatisfy(env e, method f, calldataarg args) filtered { f -> isOwnerOnly(f) } {
    require e.msg.sender == owner();
    f(e, args);
    satisfy true;
}

rule aclGatedRejectsWrongCaller(env e, method f, calldataarg args) filtered { f -> isAclGated(f) } {
    require !aclAllowedG[e.msg.sender];
    f@withrevert(e, args);
    assert lastReverted;
}

rule aclGatedSatisfy(env e, method f, calldataarg args) filtered { f -> isAclGated(f) } {
    require aclAllowedG[e.msg.sender];
    f(e, args);
    satisfy true;
}

rule acceptOwnershipOnlyPendingOwner(env e) {
    address pending0 = pendingOwner();
    acceptOwnership(e);
    assert e.msg.sender == pending0 && owner() == pending0;
}

rule acceptOwnershipSatisfy(env e) {
    acceptOwnership(e);
    satisfy true;
}

/// Catch-all: reward settings change only through an ACM role or the owner; indexes only through the comptroller,
/// an ACM speed change or a claim
rule rewardSettingsChangeOnlyByAdmin(env e, method f, calldataarg args, address m, address x) filtered {
    f -> !f.isView && notInitializer(f)
} {
    address owner0 = owner();
    address comptroller0 = comptrollerAddress();
    uint256 sSpeed0 = rewardTokenSupplySpeeds(m);
    uint256 bSpeed0 = rewardTokenBorrowSpeeds(m);
    uint256 sEnd0 = supplyEndOf(m);
    uint256 bEnd0 = borrowEndOf(m);
    uint256 cSpeed0 = rewardTokenContributorSpeeds(x);
    uint256 loops0 = maxLoopsLimit();
    address acm0 = accessControlManager();
    uint256 sIdx0 = supplyIndexOf(m);
    uint256 bIdx0 = borrowIndexOf(m);
    f(e, args);
    bool acl = aclAllowedG[e.msg.sender];
    assert (rewardTokenSupplySpeeds(m) != sSpeed0 || rewardTokenBorrowSpeeds(m) != bSpeed0 ||
        supplyEndOf(m) != sEnd0 || borrowEndOf(m) != bEnd0) => acl;
    assert (rewardTokenContributorSpeeds(x) != cSpeed0 || maxLoopsLimit() != loops0 ||
        accessControlManager() != acm0) => e.msg.sender == owner0;
    assert (supplyIndexOf(m) != sIdx0 || borrowIndexOf(m) != bIdx0) => (e.msg.sender == comptroller0 || acl || isClaim(f));
    assert comptrollerAddress() == comptroller0;
}

/// A reward end date can only be set in the future, and only while the current one has not passed
rule endBlocksOnlyInFuture(env e, address[] vTokens, uint32[] supplyEnds, uint32[] borrowEnds) {
    require vTokens.length == 1;
    address m = vTokens[0];
    mathint now = nowOf(e);
    uint256 sEnd0 = supplyEndOf(m);
    setLastRewardingBlocks(e, vTokens, supplyEnds, borrowEnds);
    assert !isTimeBased();
    assert to_mathint(supplyEndOf(m)) > now && to_mathint(borrowEndOf(m)) > now;
    assert sEnd0 == 0 || to_mathint(sEnd0) > now;
}

rule endBlocksSatisfy(env e, address[] vTokens, uint32[] supplyEnds, uint32[] borrowEnds) {
    require vTokens.length == 1;
    setLastRewardingBlocks(e, vTokens, supplyEnds, borrowEnds);
    satisfy supplyEndOf(vTokens[0]) != 0;
}

rule endTimestampsOnlyInFuture(env e, address[] vTokens, uint256[] supplyEnds, uint256[] borrowEnds) {
    require vTokens.length == 1;
    address m = vTokens[0];
    mathint now = nowOf(e);
    uint256 sEnd0 = supplyEndOf(m);
    setLastRewardingBlockTimestamps(e, vTokens, supplyEnds, borrowEnds);
    assert isTimeBased();
    assert to_mathint(supplyEndOf(m)) > now && to_mathint(borrowEndOf(m)) > now;
    assert sEnd0 == 0 || to_mathint(sEnd0) > now;
}

rule endTimestampsSatisfy(env e, address[] vTokens, uint256[] supplyEnds, uint256[] borrowEnds) {
    require vTokens.length == 1;
    setLastRewardingBlockTimestamps(e, vTokens, supplyEnds, borrowEnds);
    satisfy supplyEndOf(vTokens[0]) != 0;
}
