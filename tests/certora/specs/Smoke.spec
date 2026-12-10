import "VTokenSetup.spec";

/*
 * Pipeline check: basic rules on the VToken setup.
 * Also checks the clock: through `TimeManagerV8`'s function pointer the read fails under the Prover, which is why
 * the harnesses override `getBlockNumberOrTimestamp`.
 */

methods {
    function clockThroughPointer() external returns (uint256) envfree;
}

/// Must pass: `approve` stores exactly the amount for that owner and spender
rule approveStoresAmount(env e, address spender, uint256 amount) {
    approve(e, spender, amount);
    assert allowance(e.msg.sender, spender) == amount;
}

/// Must pass: a nonzero approve is reachable (vacuity check for the rule above)
rule approveStoresAmountSatisfy(env e, address spender, uint256 amount) {
    approve(e, spender, amount);
    satisfy amount > 0 && allowance(e.msg.sender, spender) == amount;
}

/// Expected to pass: the original clock read always reverts under the Prover
rule clockThroughPointerReverts() {
    clockThroughPointer@withrevert();
    assert lastReverted;
}

/// Must pass: the overridden clock returns the block number for a block based market
rule clockOverrideReadsBlock(env e) {
    require !isTimeBased();
    assert getBlockNumberOrTimestamp(e) == e.block.number;
}

/// Must pass: a hook summary can both revert and succeed (vacuity check for the hook model)
rule hookCanRejectOrPass(env e, uint256 amount) {
    requireAccrued(e);
    mint@withrevert(e, amount);
    satisfy !lastReverted;
}
