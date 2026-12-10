import "PoolRegistrySetup.spec";

/*
 * PoolRegistry: the pool directory and market listing.
 * Pool names and metadata are strings: the conf bounds hashed strings at 256 bytes with optimistic hashing.
 */

definition aclGated(method f) returns bool =
    f.selector == sig:addPool(string, address, uint256, uint256, uint256).selector ||
    f.selector == sig:addMarket(PoolRegistry.AddMarketInput).selector ||
    f.selector == sig:setPoolName(address, string).selector ||
    f.selector == sig:updatePoolMetadata(address, PoolRegistryInterface.VenusPoolMetaData).selector;

definition ownerGated(method f) returns bool =
    f.selector == sig:setAccessControlManager(address).selector ||
    f.selector == sig:transferOwnership(address).selector ||
    f.selector == sig:renounceOwnership().selector;

definition isAddMarket(method f) returns bool = f.selector == sig:addMarket(PoolRegistry.AddMarketInput).selector;
definition isAddPool(method f) returns bool =
    f.selector == sig:addPool(string, address, uint256, uint256, uint256).selector;

/// The rule starts with no Comptroller listing and no mint recorded. These and the `mintedG == 0` requires below
/// reset bookkeeping ghosts, not contract state.
function freshRecords() {
    require supportCallsG == 0;
    require mintCallsG == 0;
}

/* ---------- a market points back to its pool ---------- */

/// The registry's market for a pool and token belongs to that pool and has that token as its underlying
invariant marketPointsBackToPool(address comptroller, address asset)
    getVTokenForAsset(comptroller, asset) != 0 =>
        vComptrollerG[getVTokenForAsset(comptroller, asset)] == comptroller &&
        vUnderlyingG[getVTokenForAsset(comptroller, asset)] == asset;

/// A market is registered under one pool and one token only
rule marketRegisteredOnce(address c1, address a1, address c2, address a2) {
    requireInvariant marketPointsBackToPool(c1, a1);
    requireInvariant marketPointsBackToPool(c2, a2);
    address v = getVTokenForAsset(c1, a1);
    assert v != 0 && getVTokenForAsset(c2, a2) == v => c1 == c2 && a1 == a2;
}

/// Once set, the market for a pool and token never changes, and only `addMarket` sets it
rule marketEntryNeverChanges(env e, method f, calldataarg args, address comptroller, address asset)
    filtered { f -> !f.isView }
{
    address before = getVTokenForAsset(comptroller, asset);
    f(e, args);
    address after = getVTokenForAsset(comptroller, asset);
    assert before != 0 => after == before;
    assert after != before => isAddMarket(f);
}

/* ---------- addMarket ---------- */

/// `addMarket` lists the market once, in the Comptroller the market itself names, and that pool is registered
rule addMarketListsInOwnPool(env e, PoolRegistry.AddMarketInput input) {
    freshRecords();
    address v = input.vToken;
    address comptroller = vComptrollerG[v];
    address asset = vUnderlyingG[v];
    address before = getVTokenForAsset(comptroller, asset);

    addMarket(e, input);

    assert before == 0;
    assert poolCreatorG[comptroller] != 0;
    assert supportCallsG == 1 && supportComptrollerG == comptroller && supportMarketG == v;
    assert getVTokenForAsset(comptroller, asset) == v;
}

rule addMarketSatisfy(env e, PoolRegistry.AddMarketInput input) {
    freshRecords();
    require mintedG[input.vToken][input.vTokenReceiver] == 0;
    addMarket(e, input);
    satisfy mintedG[input.vToken][input.vTokenReceiver] > 0;
}

/// No function other than `addMarket` lists a market in any Comptroller
rule onlyAddMarketListsMarkets(env e, method f, calldataarg args) filtered { f -> !f.isView && !isAddMarket(f) } {
    freshRecords();
    f(e, args);
    assert supportCallsG == 0;
}

/// `addMarket` supplies exactly the initial supply to the new market for the receiver, at the market's mint formula,
/// and the registry keeps none of the underlying
rule addMarketMintsInitialSupply(env e, PoolRegistry.AddMarketInput input) {
    freshRecords();
    address v = input.vToken;
    // Safe: the caller is governance through the ACM, never the registry itself or the market being added. The
    // market is a vToken, never the registry.
    require e.msg.sender != currentContract && e.msg.sender != v && v != currentContract;
    address token = vUnderlyingG[v];
    uint256 registryBalance = tokenBalG[token][currentContract];
    uint256 marketBalance = tokenBalG[token][v];
    uint256 rate = vRateG[v];
    require mintedG[v][input.vTokenReceiver] == 0;

    addMarket(e, input);

    assert mintCallsG == 1;
    assert mintedG[v][input.vTokenReceiver] == (input.initialSupply * 10^18) / rate;
    assert tokenBalG[token][currentContract] == registryBalance;
    assert tokenBalG[token][v] == marketBalance + input.initialSupply;
    assert tokenAllowanceG[token][currentContract][v] == 0;
}

/// Every new market starts with some vTokens when the initial supply is worth at least one vToken. Those vTokens
/// protect the exchange rate only while the receiver keeps them; nothing here stops a later redeem.
rule addMarketMintsSomeVTokensAboveOneVToken(env e, PoolRegistry.AddMarketInput input) {
    freshRecords();
    // Safe: the registry never calls itself, and the market is never the registry. The second require is the case
    // this rule covers.
    require e.msg.sender != currentContract && input.vToken != currentContract;
    require input.initialSupply * 10^18 >= to_mathint(vRateG[input.vToken]);
    require mintedG[input.vToken][input.vTokenReceiver] == 0;
    addMarket(e, input);
    assert mintedG[input.vToken][input.vTokenReceiver] > 0;
}

/* ---------- one pool per Comptroller ---------- */

/// No pool id above the count is in use
invariant noPoolBeyondCount(uint256 id)
    id == 0 || id > numberOfPoolsG => poolIdG[id] == 0;

/// Every pool id in use names a registered pool
invariant registeredPoolHasCreator(uint256 id)
    id >= 1 && id <= numberOfPoolsG => poolCreatorG[poolIdG[id]] != 0
    {
        preserved addPool(string name, address comptroller, uint256 cf, uint256 li, uint256 minColl) with (env e) {
            // Safe: no transaction comes from address zero
            require e.msg.sender != 0;
        }
    }

/// A registered pool record is stored under its own Comptroller
invariant poolRecordMatchesKey(address comptroller)
    poolCreatorG[comptroller] != 0 => poolComptrollerG[comptroller] == comptroller;

/// Two pool ids never name the same Comptroller: one pool per Comptroller
invariant poolIdsDistinct(uint256 i, uint256 j)
    i >= 1 && i < j && j <= numberOfPoolsG => poolIdG[i] != poolIdG[j]
    {
        preserved addPool(string name, address comptroller, uint256 cf, uint256 li, uint256 minColl) with (env e) {
            requireInvariant registeredPoolHasCreator(i);
            requireInvariant registeredPoolHasCreator(j);
        }
    }

/// A registered pool keeps its creator and Comptroller, and a pool id keeps its Comptroller
rule poolRecordNeverChanges(env e, method f, calldataarg args, address comptroller, uint256 id)
    filtered { f -> !f.isView }
{
    requireInvariant noPoolBeyondCount(id);
    address creator = poolCreatorG[comptroller];
    address stored = poolComptrollerG[comptroller];
    address idComptroller = poolIdG[id];
    f(e, args);
    assert creator != 0 => poolCreatorG[comptroller] == creator && poolComptrollerG[comptroller] == stored;
    assert idComptroller != 0 => poolIdG[id] == idComptroller;
}

/// `addPool` refuses a Comptroller that already has a pool
rule addPoolRefusesRegisteredComptroller(env e, string name, address comptroller, uint256 cf, uint256 li, uint256 mc) {
    bool registered = poolCreatorG[comptroller] != 0;
    addPool@withrevert(e, name, comptroller, cf, li, mc);
    assert registered => lastReverted;
}

rule addPoolSatisfy(env e, string name, address comptroller, uint256 cf, uint256 li, uint256 mc) {
    uint256 n = numberOfPoolsG;
    uint256 id = addPool(e, name, comptroller, cf, li, mc);
    satisfy id == n + 1 && poolIdG[id] == comptroller;
}

/* ---------- access ---------- */

/// Every ACM-gated function reverts for a caller the Access Control Manager does not allow
rule aclGatedRejectWrongCaller(env e, method f, calldataarg args) filtered { f -> aclGated(f) } {
    bool allowed = aclAllowedG[e.msg.sender];
    f@withrevert(e, args);
    assert !allowed => lastReverted;
}

/// Every onlyOwner function reverts for anyone but the owner
rule ownerGatedRejectWrongCaller(env e, method f, calldataarg args) filtered { f -> ownerGated(f) } {
    address owner0 = owner();
    f@withrevert(e, args);
    assert e.msg.sender != owner0 => lastReverted;
}

/// Only the pending owner can accept ownership
rule acceptOwnershipOnlyPendingOwner(env e) {
    address pending0 = pendingOwner();
    acceptOwnership@withrevert(e);
    assert e.msg.sender != pending0 => lastReverted;
}

/// Reachability for the three access rules: each gated function can succeed
rule gatedFunctionsSatisfy(env e, method f, calldataarg args)
    filtered { f -> aclGated(f) || ownerGated(f) || f.selector == sig:acceptOwnership().selector }
{
    freshRecords();
    f(e, args);
    satisfy true;
}
