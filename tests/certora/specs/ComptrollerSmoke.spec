import "ComptrollerSetup.spec";

/*
 * Pipeline check for the Comptroller setup, run on both the plain and the spoke Comptroller: a basic rule and
 * reachability of the main paths through the market summaries.
 */

/// Must pass: `updateDelegate` stores exactly the flag asked for
rule updateDelegateStoresFlag(env e, address delegate, bool approved) {
    updateDelegate(e, delegate, approved);
    assert approvedDelegates(e.msg.sender, delegate) == approved;
}

/// Must pass: a heal can complete through the market summaries
rule healAccountReachable(env e, address user) {
    healAccount(e, user);
    satisfy true;
}

/// Must pass: a batch liquidation can complete through the market summaries
rule liquidateAccountReachable(env e, address borrower, ComptrollerStorage.LiquidationOrder[] orders) {
    require orders.length == 1;
    liquidateAccount(e, borrower, orders);
    satisfy true;
}
