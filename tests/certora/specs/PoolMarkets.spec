import "ComptrollerSetup.spec";

/*
 * Which markets a pool's Comptroller lists, and which markets an account's health reads. Runs on the plain and the
 * spoke Comptroller. Loops run at most twice (`loop_iter` 2, optimistic), so results hold for at most two markets
 * in `allMarkets` and at most two entered markets per account.
 */

/// Markets ever pushed to `allMarkets`. The array is never popped or overwritten, so a market stays known.
ghost mapping(address => bool) knownMarketG {
    init_state axiom forall address m. !knownMarketG[m];
}

hook Sstore allMarkets[INDEX uint256 i] address v {
    knownMarketG[v] = true;
}

/// A listed market was added to this Comptroller's `allMarkets`
invariant listedMarketIsKnown(address m)
    marketListed(m) => knownMarketG[m];

/// An account is only ever a member of markets this Comptroller listed
invariant memberMarketIsKnown(address m, address account)
    membership(m, account) => knownMarketG[m]
    {
        preserved {
            requireInvariant listedMarketIsKnown(m);
        }
    }

/// Only the pool registry lists a market, through `supportMarket`
rule listingOnlyByRegistry(env e, method f, calldataarg args, address m) filtered { f -> !f.isView } {
    bool before = marketListed(m);
    f(e, args);
    assert !before && marketListed(m) =>
        f.selector == sig:supportMarket(address).selector && e.msg.sender == poolRegistry();
}

rule supportMarketSatisfy(env e, address m) {
    bool before = marketListed(m);
    supportMarket(e, m);
    satisfy !before && marketListed(m);
}

/// An unlisted market that was listed before never comes back: `supportMarket` refuses a market already in
/// `allMarkets`
rule unlistedMarketNeverRelisted(env e, method f, calldataarg args, address m, uint256 i) filtered { f -> !f.isView } {
    require i < allMarketsLength() && marketAt(i) == m;
    require !marketListed(m);
    f(e, args);
    assert !marketListed(m);
}

rule unlistMarketSatisfy(env e, address m) {
    unlistMarket(e, m);
    satisfy !marketListed(m);
}

/// The markets the liquidity snapshot reads (`getAssetsIn`) are all listed in this Comptroller
rule assetsInOnlyListed(env e, address account, uint256 i) {
    address[] assets = getAssetsIn(e, account);
    assert i < assets.length => marketListed(assets[i]);
}

rule assetsInSatisfy(env e, address account) {
    address[] assets = getAssetsIn(e, account);
    satisfy assets.length > 0;
}

/// An entered market that is no longer listed adds nothing to the account's liquidity or shortfall
rule unlistedEntryIgnoredByLiquidity(env e, address account, address m) {
    require assetsLength(account) == 1 && assetAt(account, 0) == m;
    require !marketListed(m);
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(e, account);
    assert liquidity == 0 && shortfall == 0;
}

rule listedEntryCountsSatisfy(env e, address account, address m) {
    require assetsLength(account) == 1 && assetAt(account, 0) == m;
    uint256 err; uint256 liquidity; uint256 shortfall;
    err, liquidity, shortfall = getAccountLiquidity(e, account);
    satisfy liquidity > 0;
}
