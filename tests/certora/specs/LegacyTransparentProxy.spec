/*
 * hardhat-deploy `TransparentUpgradeableProxy` (node_modules/hardhat-deploy/solc_0.8/openzeppelin), the proxy in front
 * of PoolRegistry, Shortfall and the RewardsDistributors on BNB Chain (mainnet and testnet), Ethereum, Arbitrum and
 * opBNB, through `LegacyTransparentProxyHarness`. The admin lives in the EIP-1967 admin slot and the current admin can
 * move it with `changeAdmin`. Every admin function has `ifAdmin`: any other caller is forwarded to the implementation.
 *
 * The fallback, and a non-admin call to an admin function (which falls through to it), run the implementation's
 * code by `delegatecall` in this storage. The unresolved summary below makes that call change nothing here: no
 * implementation behind these proxies (PoolRegistry, Shortfall, RewardsDistributor) writes the EIP-1967 slots. That
 * is read from the code, not proved. The same summary covers the setup call in `upgradeToAndCall`.
 * The fallback itself is left out of the parametric rules.
 */

methods {
    function implementationSlot() external returns (address) envfree;
    function adminSlot() external returns (address) envfree;

    unresolved external in LegacyTransparentProxyHarness._ => DISPATCH [] default NONDET;
}

definition isUpgrade(method f) returns bool =
    f.selector == sig:upgradeTo(address).selector || f.selector == sig:upgradeToAndCall(address, bytes).selector;

definition isAdminFunction(method f) returns bool =
    isUpgrade(f) ||
    f.selector == sig:changeAdmin(address).selector ||
    f.selector == sig:admin().selector ||
    f.selector == sig:implementation().selector;

// ---------------------------------------------------------------- implementation slot

/// The implementation changes only through `upgradeTo` or `upgradeToAndCall`, called by the admin
rule implementationChangesOnlyByAdmin(env e, method f, calldataarg args) filtered { f -> !f.isFallback && !f.isView } {
    address impl0 = implementationSlot();
    address admin0 = adminSlot();
    f(e, args);
    assert implementationSlot() != impl0 => isUpgrade(f) && e.msg.sender == admin0;
}

rule implementationChangesOnlyByAdminSatisfy(env e, method f, calldataarg args) filtered { f -> isUpgrade(f) } {
    address impl0 = implementationSlot();
    f(e, args);
    satisfy implementationSlot() != impl0;
}

/// The admin's `upgradeTo` sets exactly the implementation asked for
rule upgradeToSetsImplementation(env e, address newImplementation) {
    require e.msg.sender == adminSlot();
    upgradeTo(e, newImplementation);
    assert implementationSlot() == newImplementation;
}

rule upgradeToSatisfy(env e, address newImplementation) {
    require e.msg.sender == adminSlot();
    address impl0 = implementationSlot();
    upgradeTo(e, newImplementation);
    satisfy implementationSlot() != impl0;
}

/// The admin's `upgradeToAndCall` sets exactly the implementation asked for
rule upgradeToAndCallSetsImplementation(env e, address newImplementation, bytes data) {
    require e.msg.sender == adminSlot();
    upgradeToAndCall(e, newImplementation, data);
    assert implementationSlot() == newImplementation;
}

rule upgradeToAndCallSatisfy(env e, address newImplementation, bytes data) {
    require e.msg.sender == adminSlot();
    address impl0 = implementationSlot();
    upgradeToAndCall(e, newImplementation, data);
    satisfy implementationSlot() != impl0;
}

// ---------------------------------------------------------------- admin slot

/// The admin changes only through `changeAdmin`, called by the current admin
rule adminChangesOnlyByChangeAdmin(env e, method f, calldataarg args) filtered { f -> !f.isFallback && !f.isView } {
    address admin0 = adminSlot();
    f(e, args);
    assert adminSlot() != admin0 => f.selector == sig:changeAdmin(address).selector && e.msg.sender == admin0;
}

rule adminChangesOnlyByChangeAdminSatisfy(env e, method f, calldataarg args)
    filtered { f -> f.selector == sig:changeAdmin(address).selector } {
    address admin0 = adminSlot();
    f(e, args);
    satisfy adminSlot() != admin0;
}

/// The admin's `changeAdmin` sets exactly the admin asked for
rule changeAdminSetsAdmin(env e, address newAdmin) {
    require e.msg.sender == adminSlot();
    changeAdmin(e, newAdmin);
    assert adminSlot() == newAdmin;
}

rule changeAdminSatisfy(env e, address newAdmin) {
    require e.msg.sender == adminSlot();
    address admin0 = adminSlot();
    changeAdmin(e, newAdmin);
    satisfy adminSlot() != admin0;
}

// ---------------------------------------------------------------- non-admin callers

/// A non-admin call to an admin function is forwarded to the implementation and leaves both slots unchanged
rule nonAdminCallLeavesSlots(env e, method f, calldataarg args) filtered { f -> isAdminFunction(f) } {
    address impl0 = implementationSlot();
    address admin0 = adminSlot();
    require e.msg.sender != admin0;
    f(e, args);
    assert implementationSlot() == impl0 && adminSlot() == admin0;
}

/// Reachability of the non-admin branch: each admin function, called by a non-admin, is forwarded and succeeds
rule nonAdminCallLeavesSlotsSatisfy(env e, method f, calldataarg args) filtered { f -> isAdminFunction(f) } {
    require e.msg.sender != adminSlot();
    f(e, args);
    satisfy true;
}

/// Reachability of forwarding: a non-admin `upgradeTo` to a new address succeeds without moving the implementation,
/// which only the forwarded path can do
rule nonAdminUpgradeToForwardedSatisfy(env e, address newImplementation) {
    address impl0 = implementationSlot();
    require e.msg.sender != adminSlot();
    require newImplementation != impl0;
    upgradeTo(e, newImplementation);
    satisfy implementationSlot() == impl0;
}
