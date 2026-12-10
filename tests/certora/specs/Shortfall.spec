import "ShortfallSetup.spec";

/*
 * Shortfall auctions: tokens held for bidders, bid order and refunds, payments to markets, access control.
 *
 * Solvency is proved per pool and per call: every call keeps (balance - total token debt - live bids of pool c)
 * unchanged for the pool it acts on, and leaves the live bids of every other pool unchanged. Summed over all pools,
 * Shortfall's balance of a token never drops below what it owes in that token, whatever the order of calls.
 * The exact-amount rules assume no fee on transfer (standard token models).
 */

/// Bound: Shortfall and the token contracts never call Shortfall, so neither can be a bidder
function callerSetup(env e) {
    require e.msg.sender != 0; // no transaction comes from address zero
    require e.msg.sender != currentContract && e.msg.sender != tokenT && e.msg.sender != tokenB;
    require e.msg.value == 0;
}

/// The current bidder is a real caller: never Shortfall itself or one of the tokens
invariant highestBidderIsOutsider(address c)
    highestBidder(c) != currentContract && highestBidder(c) != tokenT && highestBidder(c) != tokenB
    filtered { f -> notInitializer(f) }
    {
        preserved with (env e) {
            callerSetup(e);
        }
    }

/// Shared setup for the solvency rules. The risk fund is a separate contract, set once at initialize.
function solvencySetup(env e, address c) {
    callerSetup(e);
    auctionShape(c);
    requireInvariant highestBidderIsOutsider(c);
    require riskFund() != currentContract;
}

function backedT(address c) returns mathint {
    return tokenT.balanceOf(currentContract) - totalTokenDebt(tokenT) - liveBids(c);
}

function backedB() returns mathint {
    return tokenB.balanceOf(currentContract) - totalTokenDebt(tokenB);
}

// ---------------------------------------------------------------- tokens held for bidders

/// A bid refunds the previous bidder (or records a claim) and holds the new bid: what Shortfall holds beyond its
/// debts and the live bids of the pool does not change
rule placeBidKeepsBidsBacked(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    mathint t0 = backedT(c);
    mathint b0 = backedB();
    placeBid(e, c, bps, start);
    assert backedT(c) == t0;
    assert backedB() == b0;
}

rule placeBidKeepsBidsBackedSatisfy(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    mathint live0 = liveBids(c);
    placeBid(e, c, bps, start);
    satisfy liveBids(c) > live0;
}

/// Closing pays the markets their bids and the winner the risk fund share: nothing held for others moves
rule closeAuctionKeepsBidsBacked(env e, address c) {
    solvencySetup(e, c);
    mathint t0 = backedT(c);
    mathint b0 = backedB();
    closeAuction(e, c);
    assert backedT(c) == t0;
    assert backedB() == b0;
    assert liveBids(c) == 0;
}

rule closeAuctionKeepsBidsBackedSatisfy(env e, address c) {
    solvencySetup(e, c);
    mathint live0 = liveBids(c);
    closeAuction(e, c);
    satisfy live0 > 0;
}

/// Starting or restarting moves no token and leaves no live bid
rule startAndRestartMoveNoTokens(env e, method f, address c) filtered {
    f -> f.selector == sig:startAuction(address).selector || f.selector == sig:restartAuction(address).selector
} {
    solvencySetup(e, c);
    uint256 t0 = tokenT.balanceOf(currentContract);
    uint256 b0 = tokenB.balanceOf(currentContract);
    uint256 dt0 = totalTokenDebt(tokenT);
    uint256 db0 = totalTokenDebt(tokenB);
    callOnPool(e, f, c);
    assert tokenT.balanceOf(currentContract) == t0 && tokenB.balanceOf(currentContract) == b0;
    assert totalTokenDebt(tokenT) == dt0 && totalTokenDebt(tokenB) == db0;
    assert liveBids(c) == 0;
}

rule startAndRestartSatisfy(env e, method f, address c) filtered {
    f -> f.selector == sig:startAuction(address).selector || f.selector == sig:restartAuction(address).selector
} {
    solvencySetup(e, c);
    callOnPool(e, f, c);
    satisfy auctionStatus(c) == STARTED();
}

/// A debt claim pays out exactly what it removes from the debt, and touches no bid
rule claimTokenDebtKeepsBidsBacked(env e, address token, uint256 amount, address c) {
    solvencySetup(e, c);
    require token == tokenT || token == tokenB;
    mathint t0 = backedT(c);
    mathint b0 = backedB();
    mathint live0 = liveBids(c);
    claimTokenDebt(e, token, amount);
    assert backedT(c) == t0;
    assert backedB() == b0;
    assert liveBids(c) == live0;
}

rule claimTokenDebtSatisfy(env e, address token, uint256 amount) {
    callerSetup(e);
    require token == tokenT;
    uint256 bal0 = tokenT.balanceOf(e.msg.sender);
    claimTokenDebt(e, token, amount);
    satisfy tokenT.balanceOf(e.msg.sender) > bal0;
}

/// Every other call moves no token, adds no debt and changes no bid
rule otherCallsMoveNoTokens(env e, method f, calldataarg args, address c) filtered {
    f -> !f.isView && notInitializer(f) && !isPoolCall(f) &&
        f.selector != sig:claimTokenDebt(address, uint256).selector
} {
    solvencySetup(e, c);
    uint256 t0 = tokenT.balanceOf(currentContract);
    uint256 b0 = tokenB.balanceOf(currentContract);
    uint256 dt0 = totalTokenDebt(tokenT);
    uint256 db0 = totalTokenDebt(tokenB);
    mathint live0 = liveBids(c);
    f(e, args);
    assert tokenT.balanceOf(currentContract) == t0 && tokenB.balanceOf(currentContract) == b0;
    assert totalTokenDebt(tokenT) == dt0 && totalTokenDebt(tokenB) == db0;
    assert liveBids(c) == live0;
}

/// A call on one pool's auction never changes the live bids of another pool
rule poolCallsLeaveOtherPoolsAlone(env e, method f, address c, address other) filtered { f -> isPoolCall(f) } {
    require c != other;
    mathint live0 = liveBids(c);
    callOnPool(e, f, other);
    assert liveBids(c) == live0;
}

// ---------------------------------------------------------------- auction order and bids

/// The status goes start, then close (or restart while stale); it never goes back to not started
rule auctionLifecycle(env e, method f, calldataarg args, address c) filtered { f -> !f.isView && notInitializer(f) } {
    uint8 s0 = auctionStatus(c);
    uint256 start0 = auctionStart(c);
    f(e, args);
    uint8 s1 = auctionStatus(c);
    assert s1 == NOT_STARTED() => s0 == NOT_STARTED();
    assert (s0 != STARTED() && s1 == STARTED()) => f.selector == sig:startAuction(address).selector;
    assert (s0 == STARTED() && s1 == ENDED()) => f.selector == sig:closeAuction(address).selector;
    assert (s0 == STARTED() && s1 == STARTED() && auctionStart(c) != start0) =>
        f.selector == sig:restartAuction(address).selector;
}

/// Reachability of the whole order: start, one bid, close
rule auctionRunsStartBidClose(env e1, env e2, env e3, address c, uint256 bps) {
    startAuction(e1, c);
    placeBid(e2, c, bps, auctionStart(c));
    closeAuction(e3, c);
    satisfy auctionStatus(c) == ENDED();
}

/// A close needs a started auction with a bidder, and the wait after the last bid must be over
rule closeOnlyAfterBidAndWait(env e, address c) {
    uint8 s0 = auctionStatus(c);
    address bidder0 = highestBidder(c);
    uint256 last0 = highestBidClock(c);
    uint256 wait0 = nextBidderBlockLimit();
    mathint now = isTimeBased() ? e.block.timestamp : e.block.number;
    closeAuction(e, c);
    assert s0 == STARTED() && bidder0 != 0 && now > last0 + wait0;
}

/// Each bid must beat the last: a higher share of the debt (large pool debt) or a lower share of the risk fund
/// (large risk fund); the first bid must reach the start bid
rule bidMustBeatLast(env e, address c, uint256 bps, uint256 start) {
    uint8 type0 = auctionType(c);
    uint8 s0 = auctionStatus(c);
    address bidder0 = highestBidder(c);
    uint256 high0 = highestBidBps(c);
    uint256 startBps0 = startBidBps(c);
    placeBid(e, c, bps, start);
    assert s0 == STARTED() && bps > 0 && bps <= 10000;
    assert type0 == LARGE_POOL_DEBT() => (bidder0 != 0 ? bps > high0 : bps >= startBps0);
    assert type0 == LARGE_RISK_FUND() => (bidder0 != 0 ? bps < high0 : bps <= startBps0);
    assert highestBidder(c) == e.msg.sender && highestBidBps(c) == bps;
}

rule firstBidSatisfy(env e, address c, uint256 bps, uint256 start) {
    require highestBidder(c) == 0;
    placeBid(e, c, bps, start);
    satisfy true;
}

rule outbidSatisfy(env e, address c, uint256 bps, uint256 start) {
    require highestBidder(c) != 0 && highestBidder(c) != e.msg.sender;
    placeBid(e, c, bps, start);
    satisfy true;
}

/// An outbid bidder gets back exactly what Shortfall received from them: as tokens, or as a debt they can claim
rule outbidBidderGetsExactRefund(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    address outbid = highestBidder(c);
    require outbid != 0 && outbid != e.msg.sender;
    mathint owed = liveBids(c);
    mathint bal0 = tokenT.balanceOf(outbid);
    mathint debt0 = tokenDebt(tokenT, outbid);
    placeBid(e, c, bps, start);
    assert tokenT.balanceOf(outbid) - bal0 + tokenDebt(tokenT, outbid) - debt0 == owed;
}

rule outbidRefundPaidSatisfy(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    address outbid = highestBidder(c);
    require outbid != 0 && outbid != e.msg.sender;
    uint256 bal0 = tokenT.balanceOf(outbid);
    placeBid(e, c, bps, start);
    satisfy tokenT.balanceOf(outbid) > bal0;
}

rule outbidRefundAsDebtSatisfy(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    address outbid = highestBidder(c);
    require outbid != 0 && outbid != e.msg.sender;
    uint256 debt0 = tokenDebt(tokenT, outbid);
    placeBid(e, c, bps, start);
    satisfy tokenDebt(tokenT, outbid) > debt0;
}

// ---------------------------------------------------------------- payments to markets

/// Every live bid of the pool is at most the bad debt the auction recorded for that market
function bidsWithinDebt(address c) returns bool {
    if (auctionStatus(c) != STARTED() || highestBidder(c) == 0) {
        return true;
    }
    uint256 n = auctionMarketsLength(c);
    bool first = n < 1 || bidAmountOf(c, auctionMarketAt(c, 0)) <= marketDebtOf(c, auctionMarketAt(c, 0));
    bool second = n < 2 || bidAmountOf(c, auctionMarketAt(c, 1)) <= marketDebtOf(c, auctionMarketAt(c, 1));
    return first && second;
}

/// The auction records each market's bad debt as the market reports it
rule startRecordsMarketBadDebt(env e, address c) {
    startAuction(e, c);
    uint256 n = auctionMarketsLength(c);
    assert n >= 1 => marketDebtOf(c, auctionMarketAt(c, 0)) == vBadDebtG[auctionMarketAt(c, 0)];
    assert n >= 2 => marketDebtOf(c, auctionMarketAt(c, 1)) == vBadDebtG[auctionMarketAt(c, 1)];
}

rule startRecordsMarketBadDebtSatisfy(env e, address c) {
    startAuction(e, c);
    satisfy auctionMarketsLength(c) >= 1 && marketDebtOf(c, auctionMarketAt(c, 0)) > 0;
}

/// A bid holds exactly its share of each market's bad debt: bps of it (large pool debt) or all of it (large risk
/// fund). No fee on transfer.
rule bidAmountIsShareOfMarketDebt(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    require auctionMarketsLength(c) >= 1;
    address m = auctionMarketAt(c, 0);
    mathint debt = marketDebtOf(c, m);
    uint8 type0 = auctionType(c);
    placeBid(e, c, bps, start);
    assert type0 == LARGE_POOL_DEBT() => bidAmountOf(c, m) == (debt * bps) / MAX_BPS();
    assert type0 == LARGE_RISK_FUND() => bidAmountOf(c, m) == debt;
    assert bidAmountOf(c, m) <= debt;
}

rule bidAmountLargePoolDebtSatisfy(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    require auctionType(c) == LARGE_POOL_DEBT() && auctionMarketsLength(c) >= 1;
    placeBid(e, c, bps, start);
    satisfy bidAmountOf(c, auctionMarketAt(c, 0)) > 0;
}

rule bidAmountLargeRiskFundSatisfy(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    require auctionType(c) == LARGE_RISK_FUND() && auctionMarketsLength(c) >= 1;
    placeBid(e, c, bps, start);
    satisfy bidAmountOf(c, auctionMarketAt(c, 0)) > 0;
}

/// No call lets a live bid exceed its market's recorded bad debt
rule liveBidsStayWithinDebt(env e, method f, calldataarg args, address c) filtered { f -> !f.isView && notInitializer(f) } {
    solvencySetup(e, c);
    require bidsWithinDebt(c);
    f(e, args);
    assert bidsWithinDebt(c);
}

/// Closing pays each market exactly its bid and reports exactly that as recovered, which is at most the bad debt the
/// auction recorded for it
rule closePaysMarketsAtMostTheirBadDebt(env e, address c) {
    solvencySetup(e, c);
    require bidsWithinDebt(c); // proved by liveBidsStayWithinDebt
    require auctionMarketsLength(c) >= 1;
    address m = auctionMarketAt(c, 0);
    require recoveredG[m] == 0;
    uint256 bid = bidAmountOf(c, m);
    uint256 debt = marketDebtOf(c, m);
    mathint bal0 = tokenT.balanceOf(m);
    closeAuction(e, c);
    assert recoveredG[m] == to_mathint(bid);
    assert tokenT.balanceOf(m) - bal0 == to_mathint(bid);
    assert recoveredG[m] <= to_mathint(debt);
}

rule closePaysMarketsSatisfy(env e, address c) {
    solvencySetup(e, c);
    require auctionMarketsLength(c) >= 1;
    address m = auctionMarketAt(c, 0);
    require recoveredG[m] == 0;
    closeAuction(e, c);
    satisfy recoveredG[m] > 0;
}

// ---------------------------------------------------------------- access control

definition isAclGated(method f) returns bool =
    f.selector == sig:updateNextBidderBlockLimit(uint256).selector ||
    f.selector == sig:updateIncentiveBps(uint256).selector ||
    f.selector == sig:updateMinimumPoolBadDebt(uint256).selector ||
    f.selector == sig:updateWaitForFirstBidder(uint256).selector ||
    f.selector == sig:pauseAuctions().selector ||
    f.selector == sig:resumeAuctions().selector;

definition isOwnerOnly(method f) returns bool =
    f.selector == sig:updatePoolRegistry(address).selector ||
    f.selector == sig:setAccessControlManager(address).selector ||
    f.selector == sig:transferOwnership(address).selector ||
    f.selector == sig:renounceOwnership().selector;

/// Every Access Control Manager gated function reverts for a caller without the role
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

/// Every owner-only function reverts for any other caller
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

rule acceptOwnershipOnlyPendingOwner(env e) {
    address pending0 = pendingOwner();
    acceptOwnership(e);
    assert e.msg.sender == pending0 && owner() == pending0;
}

rule acceptOwnershipSatisfy(env e) {
    acceptOwnership(e);
    satisfy true;
}

/// Catch-all: a setting changes only through the owner, the pending owner (ownership only) or an ACM role
rule settingsChangeOnlyByAdmin(env e, method f, calldataarg args) filtered { f -> !f.isView && notInitializer(f) } {
    address owner0 = owner();
    address pending0 = pendingOwner();
    address registry0 = poolRegistry();
    address fund0 = riskFund();
    uint256 minDebt0 = minimumPoolBadDebt();
    uint256 incentive0 = incentiveBps();
    uint256 nextBidder0 = nextBidderBlockLimit();
    bool paused0 = auctionsPaused();
    uint256 wait0 = waitForFirstBidder();
    address acm0 = accessControlManager();
    f(e, args);
    bool isAdmin = e.msg.sender == owner0 || aclAllowedG[e.msg.sender];
    assert owner() != owner0 => e.msg.sender == owner0 || e.msg.sender == pending0;
    assert pendingOwner() != pending0 => e.msg.sender == owner0 || e.msg.sender == pending0;
    assert (poolRegistry() != registry0 || accessControlManager() != acm0) => e.msg.sender == owner0;
    assert riskFund() == fund0;
    assert (minimumPoolBadDebt() != minDebt0 || incentiveBps() != incentive0 || nextBidderBlockLimit() != nextBidder0 ||
        auctionsPaused() != paused0 || waitForFirstBidder() != wait0) => isAdmin;
}
