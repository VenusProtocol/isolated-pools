/*
 * hardhat-deploy `OptimizedTransparentUpgradeableProxy` (node_modules/hardhat-deploy/solc_0.8), through
 * `TransparentProxyHarness`. It fronts SpokePoolRegistry on BNB Chain (mainnet and testnet), PoolRegistry on Base,
 * OP, Unichain and zkSync (mainnet and testnet), and RewardsDistributor on Base Sepolia, OP Sepolia, Unichain and
 * zkSync. The admin is an immutable set in the constructor, also written to the EIP-1967 admin slot; there is no
 * `changeAdmin`. The BNB Chain PoolRegistry, Shortfall and RewardsDistributor proxies use the legacy proxy, covered
 * by `LegacyTransparentProxy.spec`.
 *
 * The fallback, and a non-admin call to an admin function (which falls through to it), run the implementation's
 * code by `delegatecall` in this storage. The unresolved summary below makes that call change nothing here: no
 * implementation behind these proxies (SpokePoolRegistry, PoolRegistry, RewardsDistributor) writes the EIP-1967
 * slots. That is read from the code, not proved. The same summary covers the setup call in `upgradeToAndCall`.
 * The fallback itself is left out of the parametric rules.
 */

methods {
    function implementationSlot() external returns (address) envfree;
    function adminSlot() external returns (address) envfree;
    function immutableAdmin() external returns (address) envfree;

    unresolved external in TransparentProxyHarness._ => DISPATCH [] default NONDET;
}

definition isUpgrade(method f) returns bool =
    f.selector == sig:upgradeTo(address).selector || f.selector == sig:upgradeToAndCall(address, bytes).selector;

/// The implementation changes only through `upgradeTo` or `upgradeToAndCall`, called by the admin
rule implementationChangesOnlyByAdmin(env e, method f, calldataarg args) filtered { f -> !f.isFallback && !f.isView } {
    address impl0 = implementationSlot();
    address admin = immutableAdmin();
    f(e, args);
    assert implementationSlot() != impl0 => isUpgrade(f) && e.msg.sender == admin;
}

/// The admin, both the immutable and the EIP-1967 slot, never changes
rule adminNeverChanges(env e, method f, calldataarg args) filtered { f -> !f.isFallback && !f.isView } {
    address admin0 = immutableAdmin();
    address slot0 = adminSlot();
    f(e, args);
    assert immutableAdmin() == admin0 && adminSlot() == slot0;
}

/// The admin's `upgradeTo` sets exactly the implementation asked for
rule upgradeToSetsImplementation(env e, address newImplementation) {
    require e.msg.sender == immutableAdmin();
    upgradeTo(e, newImplementation);
    assert implementationSlot() == newImplementation;
}

rule upgradeToSatisfy(env e, address newImplementation) {
    address impl0 = implementationSlot();
    upgradeTo(e, newImplementation);
    satisfy implementationSlot() != impl0;
}

/// The admin's `upgradeToAndCall` sets exactly the implementation asked for
rule upgradeToAndCallSetsImplementation(env e, address newImplementation, bytes data) {
    require e.msg.sender == immutableAdmin();
    upgradeToAndCall(e, newImplementation, data);
    assert implementationSlot() == newImplementation;
}

rule upgradeToAndCallSatisfy(env e, address newImplementation, bytes data) {
    address impl0 = implementationSlot();
    upgradeToAndCall(e, newImplementation, data);
    satisfy implementationSlot() != impl0;
}

/// Reachability of the non-admin branch: a non-admin `upgradeTo` is forwarded to the implementation and succeeds
rule nonAdminUpgradeToForwardedSatisfy(env e, address newImplementation) {
    require e.msg.sender != immutableAdmin();
    upgradeTo(e, newImplementation);
    satisfy true;
}
