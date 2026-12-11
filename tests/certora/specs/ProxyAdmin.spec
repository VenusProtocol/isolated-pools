/*
 * hardhat-deploy `ProxyAdmin` (node_modules/hardhat-deploy/solc_0.8/openzeppelin/proxy/transparent), the
 * `DefaultProxyAdmin` that is the admin of the PoolRegistry and Shortfall proxies. Calls to a proxy are recorded,
 * so a rule can check who caused them. The getters' `staticcall`s are views and change nothing.
 */

methods {
    function owner() external returns (address) envfree;

    function _.upgradeTo(address) external => proxyCallCVL() expect void;
    function _.upgradeToAndCall(address, bytes) external => proxyCallCVL() expect void;
    function _.changeAdmin(address) external => proxyCallCVL() expect void;
    unresolved external in _._ => DISPATCH [] default NONDET;
}

/// Calls this admin sent to a proxy's admin functions in this rule
ghost mathint proxyCallsG;

function proxyCallCVL() {
    proxyCallsG = proxyCallsG + 1;
}

/// Only the owner makes the admin call a proxy's upgrade or admin functions
rule onlyOwnerReachesProxy(env e, method f, calldataarg args) filtered { f -> !f.isView } {
    // Bookkeeping ghost, not contract state
    require proxyCallsG == 0;
    address owner0 = owner();
    f(e, args);
    assert proxyCallsG > 0 => e.msg.sender == owner0;
}

rule proxyCallSatisfy(env e, method f, calldataarg args)
    filtered {
        f -> f.selector == sig:upgrade(address, address).selector ||
             f.selector == sig:upgradeAndCall(address, address, bytes).selector ||
             f.selector == sig:changeProxyAdmin(address, address).selector
    }
{
    require proxyCallsG == 0;
    f(e, args);
    satisfy proxyCallsG > 0;
}

/// The owner changes only through `transferOwnership` or `renounceOwnership`, called by the owner
rule ownerChangesOnlyByOwner(env e, method f, calldataarg args) filtered { f -> !f.isView } {
    address owner0 = owner();
    f(e, args);
    assert owner() != owner0 =>
        e.msg.sender == owner0 &&
        (f.selector == sig:transferOwnership(address).selector || f.selector == sig:renounceOwnership().selector);
}

rule ownerChangesSatisfy(env e, address newOwner) {
    address owner0 = owner();
    transferOwnership(e, newOwner);
    satisfy owner() != owner0;
}
