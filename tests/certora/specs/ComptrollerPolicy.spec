import "ComptrollerHelpers.spec";

/*
 * Market membership, policy hooks, caps, pauses and health checks of the pool Comptroller. Runs unchanged on the
 * plain Comptroller and on the SpokeComptroller; rules that call a function only one of them has run on that one.
 * Loops run at most twice (`loop_iter` 2), so every result holds for accounts with at most two entered
 * markets, two markets per call and two reward distributors.
 *
 * Supply cap: `VToken.mint`, `mintBehalf` and the native token gateway (which calls `mintBehalf`) all reach
 * `preMintHook`, so the cap is checked at the hook, for any minter and any caller.
 */

/* ---------- membership ---------- */

/// Ghost copy of `accountAssets` (length and entries), the last index each market was written at, and the
/// membership flags
ghost mapping(address => uint256) assetsLenG {
    init_state axiom forall address a. assetsLenG[a] == 0;
}
ghost mapping(address => mapping(uint256 => address)) assetsAtG;
ghost mapping(address => mapping(address => uint256)) assetPosG;
ghost mapping(address => mapping(address => bool)) memberG {
    init_state axiom forall address m. forall address a. !memberG[m][a];
}

hook Sload uint256 v accountAssets[KEY address a].length {
    require assetsLenG[a] == v;
}
hook Sstore accountAssets[KEY address a].length uint256 v {
    assetsLenG[a] = v;
}
hook Sload address v accountAssets[KEY address a][INDEX uint256 i] {
    require assetsAtG[a][i] == v;
}
hook Sstore accountAssets[KEY address a][INDEX uint256 i] address v {
    assetsAtG[a][i] = v;
    // `pop` writes zero to the freed slot; that is not a market, so its position is not recorded
    if (v != 0) {
        assetPosG[a][v] = i;
    }
}
hook Sload bool v markets[KEY address m].accountMembership[KEY address a] {
    require memberG[m][a] == v;
}
hook Sstore markets[KEY address m].accountMembership[KEY address a] bool v {
    memberG[m][a] = v;
}

/// An account's membership flag for a market is true exactly when the market is in its list, and the list has no
/// duplicates (every entry sits at its recorded position, so two equal entries would need two positions)
invariant membershipMatchesAssets(address a)
    (forall address m. memberG[m][a] <=> (assetPosG[a][m] < assetsLenG[a] && assetsAtG[a][assetPosG[a][m]] == m)) &&
    (forall uint256 i. i < assetsLenG[a] => assetPosG[a][assetsAtG[a][i]] == i && assetsAtG[a][i] != 0)
    {
        // address(0) is never listed: `supportMarket` calls `isVToken()` on it, which reverts at an address with no
        // code (real world bound; the ghost `vIsVTokenG` does not model it). Entering needs a listed market.
        preserved with (env e) {
            require !marketListed(0);
        }
    }

rule enterMarketSatisfy(env e, address vToken) {
    address[] vTokens;
    require vTokens.length == 1 && vTokens[0] == vToken;
    bool before = membership(vToken, e.msg.sender);
    enterMarkets(e, vTokens);
    satisfy !before && membership(vToken, e.msg.sender);
}

rule exitMarketSatisfy(env e, address vToken) {
    bool before = membership(vToken, e.msg.sender);
    exitMarket(e, vToken);
    satisfy before && !membership(vToken, e.msg.sender);
}

/// An unlisted market in an account's list is ignored by both health checks, even with a zero price and open debt
rule unlistedMarketIgnoredInHealth(address a, address m) {
    require assetsLength(a) == 1 && assetAt(a, 0) == m && !marketListed(m);
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity@withrevert(a);
    assert !lastReverted && liquidity == 0 && shortfall == 0;
    uint256 err1; uint256 liquidity1; uint256 shortfall1;
    err1, liquidity1, shortfall1 = getBorrowingPower@withrevert(a);
    assert !lastReverted && liquidity1 == 0 && shortfall1 == 0;
}

rule unlistedMarketIgnoredSatisfy(address a, address m) {
    require assetsLength(a) == 1 && assetAt(a, 0) == m && !marketListed(m);
    require spotPriceG[m] == 0 && vBorrowsG[m][a] > 0;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(a);
    satisfy shortfall == 0;
}

/* ---------- caps ---------- */

/// A mint is allowed only on a listed, unpaused market, and only if supply valued at the stored exchange rate
/// (rounded down) plus the amount stays within the cap. Covers every mint path, see the header.
rule mintWithinSupplyCap(env e, address vToken, address minter, uint256 amount) {
    bool paused = actionPausedFlag(vToken, MINT());
    uint256 cap = supplyCaps(vToken);
    mathint supplyValue = (vRateG[vToken] * vTotalSupplyG[vToken]) / MANTISSA();
    preMintHook@withrevert(e, vToken, minter, amount);
    bool ok = !lastReverted;
    assert ok => !paused && marketListed(vToken);
    assert ok && cap != max_uint256 => supplyValue + amount <= to_mathint(cap);
}

rule mintWithinSupplyCapSatisfy(env e, address vToken, address minter, uint256 amount) {
    preMintHook(e, vToken, minter, amount);
    satisfy supplyCaps(vToken) != max_uint256 && amount > 0;
}

/// Spoke pool only: with the market's supply allowlist on, only listed suppliers may receive minted vTokens
rule mintRespectsSupplyAllowlist(env e, address vToken, address minter, uint256 amount) {
    bool listOn = isSupplyAllowlistEnabled(vToken);
    bool allowed = isAllowedSupplier(vToken, minter);
    preMintHook(e, vToken, minter, amount);
    assert listOn => allowed;
}

rule mintRespectsSupplyAllowlistSatisfy(env e, address vToken, address minter, uint256 amount) {
    bool listOn = isSupplyAllowlistEnabled(vToken);
    preMintHook(e, vToken, minter, amount);
    satisfy listOn;
}

/// A borrow is allowed only if total borrows plus bad debt plus the amount stays within the cap
rule borrowWithinBorrowCap(env e, address vToken, address borrower, uint256 amount) {
    bool paused = actionPausedFlag(vToken, BORROW());
    uint256 cap = borrowCaps(vToken);
    mathint used = vTotalBorrowsG[vToken] + vBadDebtG[vToken];
    preBorrowHook@withrevert(e, vToken, borrower, amount);
    bool ok = !lastReverted;
    assert ok => !paused && marketListed(vToken);
    assert ok && cap != max_uint256 => used + amount <= to_mathint(cap);
}

rule borrowWithinBorrowCapSatisfy(env e, address vToken, address borrower, uint256 amount) {
    preBorrowHook(e, vToken, borrower, amount);
    satisfy borrowCaps(vToken) != max_uint256 && amount > 0 && vBadDebtG[vToken] > 0;
}

/* ---------- no action leaves its own account in shortfall ---------- */

/// Each rule applies the action to the ghost balances, then recounts with `getBorrowingPower`. Slack of 1: the hook
/// prices the change alone, floor(p*T) - floor(p*r), the recount floor(p*(T-r)) (debt: floor(p*(B+x)) against
/// floor(p*B) + floor(p*x)), and only that one market's term differs, by at most 1.

function borrowingShortfall(address a) returns uint256 {
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(a);
    return shortfall;
}

/// Sets a ghost stored borrow balance, to apply a borrow before a recount
function setVBorrows(address m, address a, uint256 amount) {
    vBorrowsG[m][a] = amount;
}

/// An allowed borrow leaves no shortfall under the collateral factor, and only the market itself can enter a
/// borrower into it
rule borrowLeavesNoShortfall(env e, address vToken, address borrower, uint256 amount) {
    requireInvariant membershipMatchesAssets(borrower);
    bool wasMember = membership(vToken, borrower);
    preBorrowHook(e, vToken, borrower, amount);
    // The vToken adds the amount to the stored balance with a checked add, so an overflowing borrow reverts
    require vBorrowsG[vToken][borrower] + amount <= max_uint256;
    setVBorrows(vToken, borrower, assert_uint256(vBorrowsG[vToken][borrower] + amount));
    assert borrowingShortfall(borrower) <= 1;
    assert membership(vToken, borrower);
    assert !wasMember => e.msg.sender == vToken;
}

rule borrowLeavesNoShortfallSatisfy(env e, address vToken, address borrower, uint256 amount) {
    bool wasMember = membership(vToken, borrower);
    preBorrowHook(e, vToken, borrower, amount);
    satisfy !wasMember && amount > 0;
}

/// An allowed redeem of a nonzero amount from an entered market leaves no shortfall. The spoke pool skips the check
/// for a zero amount, which removes nothing.
rule redeemLeavesNoShortfall(env e, address vToken, address redeemer, uint256 tokens) {
    requireInvariant membershipMatchesAssets(redeemer);
    bool member = membership(vToken, redeemer);
    preRedeemHook(e, vToken, redeemer, tokens);
    // The vToken subtracts the tokens from the balance with a checked subtraction, so redeeming more reverts
    require tokens <= vTokensG[vToken][redeemer];
    setVTokens(vToken, redeemer, assert_uint256(vTokensG[vToken][redeemer] - tokens));
    assert member && tokens > 0 => borrowingShortfall(redeemer) <= 1;
}

rule redeemLeavesNoShortfallSatisfy(env e, address vToken, address redeemer, uint256 tokens) {
    bool member = membership(vToken, redeemer);
    preRedeemHook(e, vToken, redeemer, tokens);
    satisfy member && tokens > 0 && vBorrowsG[vToken][redeemer] > 0;
}

rule transferLeavesNoShortfall(env e, address vToken, address src, address dst, uint256 tokens) {
    requireInvariant membershipMatchesAssets(src);
    bool member = membership(vToken, src);
    preTransferHook(e, vToken, src, dst, tokens);
    // The vToken subtracts the tokens from the sender with a checked subtraction, so sending more reverts
    require tokens <= vTokensG[vToken][src];
    setVTokens(vToken, src, assert_uint256(vTokensG[vToken][src] - tokens));
    assert member && tokens > 0 => borrowingShortfall(src) <= 1;
}

rule transferLeavesNoShortfallSatisfy(env e, address vToken, address src, address dst, uint256 tokens) {
    bool member = membership(vToken, src);
    preTransferHook(e, vToken, src, dst, tokens);
    satisfy member && tokens > 0;
}

/// Leaving a market succeeds only with no debt there, and only if giving up the whole balance leaves no shortfall.
/// No slack: the hook subtracts exactly the term the recount drops with the market.
rule exitLeavesNoShortfall(env e, address vToken) {
    address s = e.msg.sender;
    requireInvariant membershipMatchesAssets(s);
    bool wasMember = membership(vToken, s);
    uint256 tokens = vTokensG[vToken][s];
    uint256 owed = vBorrowsG[vToken][s];
    exitMarket(e, vToken);
    bool left = wasMember && !membership(vToken, s);
    assert left => owed == 0;
    assert left && tokens > 0 => borrowingShortfall(s) == 0;
}

rule exitLeavesNoShortfallSatisfy(env e, address vToken) {
    address s = e.msg.sender;
    bool wasMember = membership(vToken, s);
    uint256 tokens = vTokensG[vToken][s];
    exitMarket(e, vToken);
    satisfy wasMember && !membership(vToken, s) && tokens > 0 && assetsLength(s) > 0;
}

/* ---------- another user's action ---------- */

/// A healthy account stays healthy (collateral factor weighting) whatever another user calls. Admin functions are
/// trusted: lowering a factor, unlisting or swapping the oracle can change any account's health.
/// On spoke pools this holds only while the call leaves the bounded prices unchanged (see `OracleSummaries.spec`):
/// another user's borrow refreshes the protection state of shared markets, which can move them.
rule othersCannotBreakHealth(env e, method f, calldataarg args, address u) filtered {
    f -> !f.isView && !isAdminFn(f)
        && f.selector != sig:healAccount(address).selector
        // liquidateAccount(address,(address,address,uint256)[]); each harness has its own order struct type
        && f.selector != 0x2bce219c
} {
    require e.msg.sender != u;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(u);
    require shortfall == 0;
    f(e, args);
    uint256 err1; uint256 liquidity1; uint256 shortfall1;
    err1, liquidity1, shortfall1 = getBorrowingPower(u);
    assert shortfall1 == 0;
}

/* ---------- prices ---------- */

/// A zero price in any entered listed market blocks a borrow, and a zero price in the borrowed market blocks it too.
/// No balance is required: an entered market where the account holds nothing blocks as well.
rule zeroPriceBlocksBorrow(env e, address vToken, address borrower, uint256 amount, address m) {
    require assetsLength(borrower) >= 1 && assetAt(borrower, 0) == m && marketListed(m);
    bool broken = spotPriceG[m] == 0 && boundedCollateralPriceG[m] == 0;
    bool brokenBorrowed = spotPriceG[vToken] == 0;
    preBorrowHook@withrevert(e, vToken, borrower, amount);
    assert broken || brokenBorrowed => lastReverted;
}

rule zeroPriceBlocksRedeemAndTransfer(env e, address vToken, address a, address dst, uint256 tokens, address m, bool transfer) {
    require assetsLength(a) >= 1 && assetAt(a, 0) == m && marketListed(m);
    require membership(vToken, a) && tokens > 0;
    bool broken = spotPriceG[m] == 0 && boundedCollateralPriceG[m] == 0;
    if (transfer) {
        preTransferHook@withrevert(e, vToken, a, dst, tokens);
    } else {
        preRedeemHook@withrevert(e, vToken, a, tokens);
    }
    assert broken => lastReverted;
}

rule zeroPriceSatisfy(env e, address vToken, address borrower, uint256 amount, address m) {
    require assetsLength(borrower) >= 1 && assetAt(borrower, 0) == m && marketListed(m);
    preBorrowHook@withrevert(e, vToken, borrower, amount);
    satisfy lastReverted && spotPriceG[m] == 0 && boundedCollateralPriceG[m] == 0 && vTokensG[m][borrower] == 0;
}

/// The vTokens an account holds in a market it has not entered do not change its borrowing power
rule nonMemberBalanceIgnored(address u, address m, uint256 amount) {
    requireInvariant membershipMatchesAssets(u);
    require !membership(m, u);
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(u);
    setVTokens(m, u, amount);
    uint256 err1; uint256 liquidity1; uint256 shortfall1;
    err1, liquidity1, shortfall1 = getBorrowingPower(u);
    assert liquidity1 == liquidity && shortfall1 == shortfall;
}

rule nonMemberBalanceSatisfy(address u, address m, uint256 amount) {
    requireInvariant membershipMatchesAssets(u);
    require !membership(m, u) && amount != vTokensG[m][u];
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(u);
    setVTokens(m, u, amount);
    satisfy liquidity > 0;
}

/// The borrow check is at least as strict as the liquidation check: no borrowing shortfall means no liquidation
/// shortfall. Checked in two rules, by the number of entries in the account's list.
/// Per market: collateral factor at most the liquidation threshold (proved by `collateralFactorBounded` in
/// ComptrollerRisk.spec), and the deviation bounded oracle never values collateral above spot or debt below spot
/// (assumed, not proved here; spoke only, the plain pool reads spot on both checks).
function requireBorrowWeightsSafe(address m) {
    require marketCF(m) <= marketLT(m);
    require boundedCollateralPriceG[m] <= spotPriceG[m] && boundedDebtPriceG[m] >= spotPriceG[m];
}

function borrowCheckImpliesLiquidationCheck(address a) returns bool {
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(a);
    uint256 err1; uint256 liquidity1; uint256 shortfall1;
    err1, liquidity1, shortfall1 = getAccountLiquidity(a);
    return shortfall == 0 => shortfall1 == 0;
}

rule borrowCheckStricterAtMostOneMarket(address a) {
    require assetsLength(a) <= 1;
    if (assetsLength(a) == 1) {
        requireBorrowWeightsSafe(assetAt(a, 0));
    }
    assert borrowCheckImpliesLiquidationCheck(a);
}

rule borrowCheckStricterTwoMarkets(address a) {
    require assetsLength(a) == 2;
    requireBorrowWeightsSafe(assetAt(a, 0));
    requireBorrowWeightsSafe(assetAt(a, 1));
    assert borrowCheckImpliesLiquidationCheck(a);
}

rule borrowCheckStricterSatisfy(address a) {
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getBorrowingPower(a);
    uint256 err1; uint256 liquidity1; uint256 shortfall1;
    err1, liquidity1, shortfall1 = getAccountLiquidity(a);
    satisfy shortfall > 0 && shortfall1 == 0;
}

/* ---------- repay and withdraw stay open ---------- */

/// Repay is blocked only by: its pause flag, a failed oracle update of the market, the market not listed, or a
/// reward distributor reverting
rule repayOnlyBlockedBy(env e, address vToken, address borrower) {
    require e.msg.value == 0;
    require rewardsDistributorsLength() <= 2; // loop bound
    bool expected = actionPausedFlag(vToken, REPAY()) || priceUpdateRevertsG[vToken] || !marketListed(vToken) ||
        anyDistributorReverts();
    preRepayHook@withrevert(e, vToken, borrower);
    assert lastReverted <=> expected;
}

/// After a repay, the plain pool's Prime hook can block it too; the spoke hook never reverts
rule repayVerifyOnlyBlockedByPrime(env e, address vToken, address payer, address borrower, uint256 amount, uint256 index) {
    require e.msg.value == 0;
    repayBorrowVerify@withrevert(e, vToken, payer, borrower, amount, index);
    assert lastReverted => primeRevertsG(borrower, vToken);
}

/// Withdraw is blocked only by: its pause flag, the market not listed, a reward distributor reverting, or, for an
/// entered market, a failed oracle update or a liquidity check that fails or shows a shortfall
rule redeemOnlyBlockedBy(env e, address vToken, address redeemer, uint256 tokens) {
    require e.msg.value == 0;
    require rewardsDistributorsLength() <= 2 && assetsLength(redeemer) <= 2; // loop bound
    bool member = membership(vToken, redeemer);
    storage init = lastStorage;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getHypotheticalAccountLiquidity@withrevert(redeemer, vToken, tokens, 0);
    bool checkFails = lastReverted || shortfall > 0;
    bool expected = actionPausedFlag(vToken, REDEEM()) || !marketListed(vToken) || anyDistributorReverts() ||
        (member && (anyAssetUpdateFails(redeemer) || checkFails));
    preRedeemHook@withrevert(e, vToken, redeemer, tokens) at init;
    assert lastReverted => expected;
}

rule repayAndRedeemSatisfy(env e, address vToken, address a, uint256 tokens) {
    preRepayHook(e, vToken, a);
    preRedeemHook(e, vToken, a, tokens);
    satisfy membership(vToken, a) && tokens > 0;
}

/// An account with no balance and no debt in a market can always leave it, even with a broken price elsewhere.
/// Spoke pool only: the plain pool prices every entered market even for a zero amount.
rule emptyAccountCanAlwaysExit(env e, address vToken) {
    address s = e.msg.sender;
    require e.msg.value == 0;
    require assetsLength(s) <= 2; // loop bound
    requireInvariant membershipMatchesAssets(s);
    require vTokensG[vToken][s] == 0 && vBorrowsG[vToken][s] == 0;
    require marketListed(vToken) && !actionPausedFlag(vToken, EXIT_MARKET());
    // The oracle is a deployed contract (a call to an address without code reverts before any summary applies)
    require nativeCodesize[oracle()] > 0;
    exitMarket@withrevert(e, vToken);
    assert !lastReverted;
}
rule emptyAccountCanAlwaysExitSatisfy(env e, address vToken) {
    address s = e.msg.sender;
    require e.msg.value == 0;
    require assetsLength(s) <= 2; // loop bound
    requireInvariant membershipMatchesAssets(s);
    require vTokensG[vToken][s] == 0 && vBorrowsG[vToken][s] == 0;
    require marketListed(vToken) && !actionPausedFlag(vToken, EXIT_MARKET());
    require nativeCodesize[oracle()] > 0;
    exitMarket@withrevert(e, vToken);
    satisfy !lastReverted && assetsLength(s) == 1;
}

/* ---------- Prime ---------- */

/// The post action hooks revert only when Prime does, for the account and market they report. On the spoke pool
/// they never revert.
rule verifyHooksRevertOnlyFromPrime(env e, address m, address other, address a, address b, uint256 x, uint256 y, uint8 which) {
    require e.msg.value == 0;
    bool primeFails;
    if (which == 0) {
        mintVerify@withrevert(e, m, a, x, y);
        primeFails = primeRevertsG(a, m);
    } else if (which == 1) {
        redeemVerify@withrevert(e, m, a, x, y);
        primeFails = primeRevertsG(a, m);
    } else if (which == 2) {
        borrowVerify@withrevert(e, m, a, x);
        primeFails = primeRevertsG(a, m);
    } else if (which == 3) {
        liquidateBorrowVerify@withrevert(e, m, other, a, b, x, y);
        primeFails = primeRevertsG(b, m) || primeRevertsG(a, m);
    } else if (which == 4) {
        seizeVerify@withrevert(e, m, other, a, b, x);
        primeFails = primeRevertsG(b, m) || primeRevertsG(a, m);
    } else {
        transferVerify@withrevert(e, m, a, b, x);
        primeFails = primeRevertsG(a, m) || primeRevertsG(b, m);
    }
    assert lastReverted => primeFails;
}

/// Plain pool only: with no Prime set, none of the seven post action hooks reverts or calls Prime
rule noPrimeNeverBlocks(env e, address m, address other, address a, address b, uint256 x, uint256 y, uint8 which) {
    require e.msg.value == 0;
    require prime() == 0;
    require !primeUpdatedG[a][m] && !primeUpdatedG[b][m];
    if (which == 0) {
        mintVerify@withrevert(e, m, a, x, y);
    } else if (which == 1) {
        redeemVerify@withrevert(e, m, a, x, y);
    } else if (which == 2) {
        repayBorrowVerify@withrevert(e, m, other, a, x, y);
    } else if (which == 3) {
        borrowVerify@withrevert(e, m, a, x);
    } else if (which == 4) {
        liquidateBorrowVerify@withrevert(e, m, other, a, b, x, y);
    } else if (which == 5) {
        seizeVerify@withrevert(e, m, other, a, b, x);
    } else {
        transferVerify@withrevert(e, m, a, b, x);
    }
    assert !lastReverted;
    assert !primeUpdatedG[a][m] && !primeUpdatedG[b][m];
}

rule noPrimeNeverBlocksSatisfy(env e, address m, address other, address a, address b, uint256 x, uint256 y) {
    require e.msg.value == 0;
    require prime() == 0;
    liquidateBorrowVerify@withrevert(e, m, other, a, b, x, y);
    satisfy !lastReverted;
}

/// Plain pool only: a set Prime can block a hook
rule primeSatisfy(env e, address m, address a, address b, uint256 x) {
    transferVerify@withrevert(e, m, a, b, x);
    satisfy lastReverted && prime() != 0;
}

/* ---------- membership and debt ---------- */

/// Exiting a market is refused while the account owes it anything
rule exitRefusedWithDebt(env e, address vToken) {
    bool wasMember = membership(vToken, e.msg.sender);
    require vBorrowsG[vToken][e.msg.sender] != 0;
    exitMarket@withrevert(e, vToken);
    assert lastReverted && membership(vToken, e.msg.sender) == wasMember;
}

/* ---------- pauses ---------- */

/// Every hook and membership call reverts while its action is paused on its market
rule actionsRevertWhenPaused(env e, address v, address other, address a, address b, uint256 x, bool skip, uint8 which) {
    if (which == 0) {
        bool p = actionPausedFlag(v, MINT());
        preMintHook@withrevert(e, v, a, x);
        assert p => lastReverted;
    } else if (which == 1) {
        bool p = actionPausedFlag(v, REDEEM());
        preRedeemHook@withrevert(e, v, a, x);
        assert p => lastReverted;
    } else if (which == 2) {
        bool p = actionPausedFlag(v, BORROW());
        preBorrowHook@withrevert(e, v, a, x);
        assert p => lastReverted;
    } else if (which == 3) {
        bool p = actionPausedFlag(v, REPAY());
        preRepayHook@withrevert(e, v, a);
        assert p => lastReverted;
    } else if (which == 4) {
        bool p = actionPausedFlag(v, SEIZE());
        preSeizeHook@withrevert(e, v, other, a, b);
        assert p => lastReverted;
    } else if (which == 5) {
        // Forced and normal liquidations alike
        bool p = actionPausedFlag(v, LIQUIDATE());
        preLiquidateHook@withrevert(e, v, other, a, x, skip);
        assert p => lastReverted;
    } else if (which == 6) {
        bool p = actionPausedFlag(v, TRANSFER());
        preTransferHook@withrevert(e, v, a, b, x);
        assert p => lastReverted;
    } else if (which == 7) {
        bool p = actionPausedFlag(v, ENTER_MARKET());
        address[] vTokens;
        require vTokens.length == 1 && vTokens[0] == v;
        enterMarkets@withrevert(e, vTokens);
        assert p => lastReverted;
    } else {
        bool p = actionPausedFlag(v, EXIT_MARKET());
        exitMarket@withrevert(e, v);
        assert p => lastReverted;
    }
}

/// Spoke pool only: entering a market for another account respects the enter pause too
rule enterForAccountRevertsWhenPaused(env e, address account, address v) {
    bool p = actionPausedFlag(v, ENTER_MARKET());
    enterMarketForAccount@withrevert(e, account, v);
    assert p => lastReverted;
}

rule pausedActionsSatisfy(env e, address v, address a, uint256 x) {
    preMintHook@withrevert(e, v, a, x);
    satisfy !lastReverted;
}
