/*
 * OpenZeppelin `UpgradeableBeacon` (node_modules/@openzeppelin/contracts 4.9.6), the beacon behind every vToken and
 * Comptroller proxy; spoke pools have beacons of their own of the same contract. A `BeaconProxy` has no function
 * besides its fallback and only writes its beacon slot in its constructor, so the beacon decides the code.
 */

methods {
    function implementation() external returns (address) envfree;
    function owner() external returns (address) envfree;
}

/// The implementation changes only through `upgradeTo`, called by the owner
rule implementationChangesOnlyByOwner(env e, method f, calldataarg args) filtered { f -> !f.isView } {
    address impl0 = implementation();
    address owner0 = owner();
    f(e, args);
    assert implementation() != impl0 =>
        f.selector == sig:upgradeTo(address).selector && e.msg.sender == owner0;
}

/// `upgradeTo` reverts for anyone but the owner and otherwise sets exactly the implementation asked for
rule upgradeToOnlyOwner(env e, address newImplementation) {
    address owner0 = owner();
    upgradeTo@withrevert(e, newImplementation);
    bool reverted = lastReverted;
    assert e.msg.sender != owner0 => reverted;
    assert !reverted => implementation() == newImplementation;
}

rule upgradeToSatisfy(env e, address newImplementation) {
    address impl0 = implementation();
    upgradeTo(e, newImplementation);
    satisfy implementation() != impl0;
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
