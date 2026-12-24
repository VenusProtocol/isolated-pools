import "ShortfallSetup.spec";

/*
 * Shortfall auctions: tokens held for bidders, bid order and refunds, payments to markets, access control.
 *
 * Solvency is proved per pool and per call: every call keeps (balance - total token debt - live bids of pool c)
 * unchanged for the pool it acts on, and leaves the live bids of every other pool unchanged. Summed over all pools,
 * Shortfall's balance of a token never drops below what it owes in that token, whatever the order of calls.
 * The exact-amount rules assume no fee on transfer (standard token models). Each market of a pool has its own
 * underlying, so the solvency and payment rules are checked per token.
 */

/// Bound: Shortfall and the token contracts never call Shortfall, so neither can be a bidder
function callerSetup(env e) {
    require e.msg.sender != 0; // no transaction comes from address zero
    require e.msg.sender != currentContract && e.msg.sender != tokenT && e.msg.sender != tokenT2 &&
        e.msg.sender != tokenB;
    require e.msg.value == 0;
}

/// Sum over users of `tokenDebt[token][user]`, kept by the store hook below
ghost mapping(address => mathint) sumTokenDebtG {
    init_state axiom forall address t. sumTokenDebtG[t] == 0;
}

hook Sstore tokenDebt[KEY address token][KEY address user] uint256 newDebt (uint256 oldDebt) {
    sumTokenDebtG[token] = sumTokenDebtG[token] + newDebt - oldDebt;
}

/// The current bidder is a real caller: never Shortfall itself or one of the tokens
invariant highestBidderIsOutsider(address c)
    highestBidder(c) != currentContract && highestBidder(c) != tokenT && highestBidder(c) != tokenT2 &&
        highestBidder(c) != tokenB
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
    return tokenT.balanceOf(currentContract) - totalTokenDebt(tokenT) - liveBidAt(c, 0);
}

function backedT2(address c) returns mathint {
    return tokenT2.balanceOf(currentContract) - totalTokenDebt(tokenT2) - liveBidAt(c, 1);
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
    mathint t20 = backedT2(c);
    mathint b0 = backedB();
    placeBid(e, c, bps, start);
    assert backedT(c) == t0;
    assert backedT2(c) == t20;
    assert backedB() == b0;
}

rule placeBidKeepsBidsBackedSatisfy(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    mathint live0 = liveBids(c);
    placeBid(e, c, bps, start);
    satisfy liveBids(c) > live0;
}

rule placeBidSecondMarketSatisfy(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    placeBid(e, c, bps, start);
    satisfy liveBidAt(c, 1) > 0;
}

/// Closing pays the markets their bids and the winner the risk fund share: nothing held for others moves
rule closeAuctionKeepsBidsBacked(env e, address c) {
    solvencySetup(e, c);
    mathint t0 = backedT(c);
    mathint t20 = backedT2(c);
    mathint b0 = backedB();
    closeAuction(e, c);
    assert backedT(c) == t0;
    assert backedT2(c) == t20;
    assert backedB() == b0;
    assert liveBids(c) == 0;
}

rule closeAuctionKeepsBidsBackedSatisfy(env e, address c) {
    solvencySetup(e, c);
    mathint live0 = liveBids(c);
    closeAuction(e, c);
    satisfy live0 > 0;
}

rule closeAuctionSecondMarketSatisfy(env e, address c) {
    solvencySetup(e, c);
    mathint live0 = liveBidAt(c, 1);
    closeAuction(e, c);
    satisfy live0 > 0;
}

/// Closing pays the risk fund share to the winner and to no one else: the winner's base asset balance plus what
/// Shortfall owes them in it rises by exactly the share the code computes from the auction
rule closeAuctionPaysWinnerExactShare(env e, address c, address other) {
    solvencySetup(e, c);
    address winner = highestBidder(c);
    require winner != riskFund(); // the risk fund contract has no function that bids
    require other != winner && other != currentContract && other != riskFund();
    mathint seized = seizedRiskFund(c);
    mathint share = auctionType(c) == LARGE_POOL_DEBT() ? seized : (seized * highestBidBps(c)) / MAX_BPS();
    mathint w0 = tokenB.balanceOf(winner) + tokenDebt(tokenB, winner);
    uint256 otherBal0 = tokenB.balanceOf(other);
    uint256 otherDebt0 = tokenDebt(tokenB, other);
    closeAuction(e, c);
    assert tokenB.balanceOf(winner) + tokenDebt(tokenB, winner) == w0 + share;
    assert tokenB.balanceOf(other) == otherBal0 && tokenDebt(tokenB, other) == otherDebt0;
}

rule closeAuctionPaysWinnerLargePoolDebtSatisfy(env e, address c) {
    solvencySetup(e, c);
    address winner = highestBidder(c);
    require winner != riskFund(); // the risk fund contract has no function that bids
    require auctionType(c) == LARGE_POOL_DEBT();
    mathint w0 = tokenB.balanceOf(winner) + tokenDebt(tokenB, winner);
    closeAuction(e, c);
    satisfy tokenB.balanceOf(winner) + tokenDebt(tokenB, winner) > w0;
}

rule closeAuctionPaysWinnerLargeRiskFundSatisfy(env e, address c) {
    solvencySetup(e, c);
    address winner = highestBidder(c);
    require winner != riskFund(); // the risk fund contract has no function that bids
    require auctionType(c) == LARGE_RISK_FUND();
    mathint w0 = tokenB.balanceOf(winner) + tokenDebt(tokenB, winner);
    closeAuction(e, c);
    satisfy tokenB.balanceOf(winner) + tokenDebt(tokenB, winner) > w0;
}

/// Starting or restarting moves no token and leaves no live bid
rule startAndRestartMoveNoTokens(env e, method f, address c) filtered {
    f -> f.selector == sig:startAuction(address).selector || f.selector == sig:restartAuction(address).selector
} {
    solvencySetup(e, c);
    uint256 t0 = tokenT.balanceOf(currentContract);
    uint256 t20 = tokenT2.balanceOf(currentContract);
    uint256 b0 = tokenB.balanceOf(currentContract);
    uint256 dt0 = totalTokenDebt(tokenT);
    uint256 dt20 = totalTokenDebt(tokenT2);
    uint256 db0 = totalTokenDebt(tokenB);
    callOnPool(e, f, c);
    assert tokenT.balanceOf(currentContract) == t0 && tokenT2.balanceOf(currentContract) == t20 &&
        tokenB.balanceOf(currentContract) == b0;
    assert totalTokenDebt(tokenT) == dt0 && totalTokenDebt(tokenT2) == dt20 && totalTokenDebt(tokenB) == db0;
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
    require token == tokenT || token == tokenT2 || token == tokenB;
    mathint t0 = backedT(c);
    mathint t20 = backedT2(c);
    mathint b0 = backedB();
    mathint live0 = liveBids(c);
    claimTokenDebt(e, token, amount);
    assert backedT(c) == t0;
    assert backedT2(c) == t20;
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

/// A claim lowers the caller's debt in that token by exactly the amount claimed (all of it for max uint256), and the
/// total by the same amount; no other user's debt and no other token's debt changes
rule claimTokenDebtExact(env e, address token, uint256 amount, address otherToken, address otherUser) {
    require otherToken != token || otherUser != e.msg.sender;
    mathint owed0 = tokenDebt(token, e.msg.sender);
    mathint total0 = totalTokenDebt(token);
    uint256 otherDebt0 = tokenDebt(otherToken, otherUser);
    uint256 otherTotal0 = totalTokenDebt(otherToken);
    claimTokenDebt(e, token, amount);
    mathint claimed = amount == max_uint256 ? owed0 : to_mathint(amount);
    assert tokenDebt(token, e.msg.sender) == owed0 - claimed;
    assert totalTokenDebt(token) == total0 - claimed;
    assert tokenDebt(otherToken, otherUser) == otherDebt0;
    assert otherToken != token => totalTokenDebt(otherToken) == otherTotal0;
}

/// A claim sends the claimed tokens to the caller and to no one else (standard token models, no fee on transfer)
rule claimTokenDebtPaysCaller(env e, uint256 amount, bool base, address other) {
    callerSetup(e);
    require other != e.msg.sender && other != currentContract;
    address tokenBAddr = tokenB;
    address tokenTAddr = tokenT;
    address token = base ? tokenBAddr : tokenTAddr;
    mathint owed0 = tokenDebt(token, e.msg.sender);
    mathint claimed = amount == max_uint256 ? owed0 : to_mathint(amount);
    mathint caller0 = base ? tokenB.balanceOf(e.msg.sender) : tokenT.balanceOf(e.msg.sender);
    mathint self0 = base ? tokenB.balanceOf(currentContract) : tokenT.balanceOf(currentContract);
    mathint other0 = base ? tokenB.balanceOf(other) : tokenT.balanceOf(other);
    claimTokenDebt(e, token, amount);
    mathint caller1 = base ? tokenB.balanceOf(e.msg.sender) : tokenT.balanceOf(e.msg.sender);
    mathint self1 = base ? tokenB.balanceOf(currentContract) : tokenT.balanceOf(currentContract);
    mathint other1 = base ? tokenB.balanceOf(other) : tokenT.balanceOf(other);
    assert caller1 == caller0 + claimed;
    assert self1 == self0 - claimed;
    assert other1 == other0;
}

rule claimTokenDebtPaysCallerSatisfy(env e, uint256 amount, bool base) {
    callerSetup(e);
    address tokenBAddr = tokenB;
    address tokenTAddr = tokenT;
    address token = base ? tokenBAddr : tokenTAddr;
    claimTokenDebt(e, token, amount);
    satisfy base && amount > 0;
}

rule claimTokenDebtPartialSatisfy(env e, address token, uint256 amount) {
    require amount > 0 && amount < tokenDebt(token, e.msg.sender);
    claimTokenDebt(e, token, amount);
    satisfy tokenDebt(token, e.msg.sender) > 0;
}

/// Only a claim lowers a user's debt: every other call leaves it equal or higher
rule otherCallsNeverLowerTokenDebt(env e, method f, calldataarg args, address token, address user) filtered {
    f -> !f.isView && f.selector != sig:claimTokenDebt(address, uint256).selector
} {
    uint256 debt0 = tokenDebt(token, user);
    f(e, args);
    assert tokenDebt(token, user) >= debt0;
}

rule otherCallsRaiseTokenDebtSatisfy(env e, method f, calldataarg args, address token, address user) filtered {
    f -> f.selector == sig:placeBid(address, uint256, uint256).selector ||
        f.selector == sig:closeAuction(address).selector
} {
    uint256 debt0 = tokenDebt(token, user);
    f(e, args);
    satisfy tokenDebt(token, user) > debt0;
}

/// The total debt in a token is the sum of what is owed to each user in it
invariant totalTokenDebtIsSum(address token)
    to_mathint(totalTokenDebt(token)) == sumTokenDebtG[token];

/// Every other call moves no token, adds no debt and changes no bid
rule otherCallsMoveNoTokens(env e, method f, calldataarg args, address c) filtered {
    f -> !f.isView && notInitializer(f) && !isPoolCall(f) &&
        f.selector != sig:claimTokenDebt(address, uint256).selector
} {
    solvencySetup(e, c);
    uint256 t0 = tokenT.balanceOf(currentContract);
    uint256 t20 = tokenT2.balanceOf(currentContract);
    uint256 b0 = tokenB.balanceOf(currentContract);
    uint256 dt0 = totalTokenDebt(tokenT);
    uint256 dt20 = totalTokenDebt(tokenT2);
    uint256 db0 = totalTokenDebt(tokenB);
    mathint live0 = liveBids(c);
    f(e, args);
    assert tokenT.balanceOf(currentContract) == t0 && tokenT2.balanceOf(currentContract) == t20 &&
        tokenB.balanceOf(currentContract) == b0;
    assert totalTokenDebt(tokenT) == dt0 && totalTokenDebt(tokenT2) == dt20 && totalTokenDebt(tokenB) == db0;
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
    mathint owedT = liveBidAt(c, 0);
    mathint owedT2 = liveBidAt(c, 1);
    mathint bal0 = tokenT.balanceOf(outbid);
    mathint debt0 = tokenDebt(tokenT, outbid);
    mathint bal20 = tokenT2.balanceOf(outbid);
    mathint debt20 = tokenDebt(tokenT2, outbid);
    placeBid(e, c, bps, start);
    assert tokenT.balanceOf(outbid) - bal0 + tokenDebt(tokenT, outbid) - debt0 == owedT;
    assert tokenT2.balanceOf(outbid) - bal20 + tokenDebt(tokenT2, outbid) - debt20 == owedT2;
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

rule outbidRefundSecondTokenSatisfy(env e, address c, uint256 bps, uint256 start) {
    solvencySetup(e, c);
    address outbid = highestBidder(c);
    require outbid != 0 && outbid != e.msg.sender;
    mathint got0 = tokenT2.balanceOf(outbid) + tokenDebt(tokenT2, outbid);
    placeBid(e, c, bps, start);
    satisfy tokenT2.balanceOf(outbid) + tokenDebt(tokenT2, outbid) > got0;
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

/// The risk fund share an auction offers is exact (`Shortfall.sol:447-465`): the pool's bad debt in USD plus the
/// incentive, capped at the risk fund's USD value. When the cap applies the auction is large pool debt, otherwise
/// it is large risk fund.
rule startSeizesRiskFundExact(env e, address c) {
    startAuction(e, c);
    uint256 n = auctionMarketsLength(c);
    address m0 = auctionMarketAt(c, 0);
    address m1 = auctionMarketAt(c, 1);
    mathint debt0 = n >= 1 ? spotPriceG[m0] * marketDebtOf(c, m0) / 10^18 : 0;
    mathint debt1 = n >= 2 ? spotPriceG[m1] * marketDebtOf(c, m1) / 10^18 : 0;
    mathint badDebt = debt0 + debt1;
    mathint owed = badDebt + badDebt * incentiveBps() / MAX_BPS();
    mathint fund = assetPriceG[tokenB] * poolReservesG[c] / 10^18;
    bool capped = owed >= fund;
    assert to_mathint(seizedRiskFund(c)) == (capped ? fund : owed);
    assert auctionType(c) == (capped ? LARGE_POOL_DEBT() : LARGE_RISK_FUND());
}

rule startSeizesRiskFundCappedSatisfy(env e, address c) {
    startAuction(e, c);
    satisfy auctionType(c) == LARGE_POOL_DEBT() && seizedRiskFund(c) > 0;
}

rule startSeizesRiskFundUncappedSatisfy(env e, address c) {
    startAuction(e, c);
    satisfy auctionType(c) == LARGE_RISK_FUND() && auctionMarketsLength(c) == 2;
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

/// Closing pays each market (index `i`) exactly its bid in its own underlying and reports exactly that as recovered,
/// which is at most the bad debt the auction recorded for it
rule closePaysMarketsAtMostTheirBadDebt(env e, address c, uint256 i) {
    solvencySetup(e, c);
    require bidsWithinDebt(c); // proved by liveBidsStayWithinDebt
    require i < auctionMarketsLength(c);
    address m = auctionMarketAt(c, i);
    require recoveredG[m] == 0;
    uint256 bid = bidAmountOf(c, m);
    uint256 debt = marketDebtOf(c, m);
    mathint bal0 = marketTokenBalance(i, m);
    closeAuction(e, c);
    assert recoveredG[m] == to_mathint(bid);
    assert marketTokenBalance(i, m) - bal0 == to_mathint(bid);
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

rule closePaysSecondMarketSatisfy(env e, address c) {
    solvencySetup(e, c);
    require auctionMarketsLength(c) == 2;
    address m = auctionMarketAt(c, 1);
    require recoveredG[m] == 0;
    mathint bal0 = tokenT2.balanceOf(m);
    closeAuction(e, c);
    satisfy recoveredG[m] > 0 && tokenT2.balanceOf(m) > bal0;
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
