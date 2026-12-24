import "VTokenCommon.spec";

/*
 * Failure reasons and reentry, under the standard token model.
 *
 * Each entry point gets "every documented condition makes the call revert". The main user actions also get "outside
 * the documented conditions the call succeeds", checked on states where no amount can overflow (values below 2^128);
 * an overflow is itself a documented failure, so the bound removes only states where it can occur.
 * Rules start from a market accrued in this block (`requireAccrued`), so the accrual inside each call does nothing;
 * the accrual's own failure is `accrueRevertsOnRateCap`.
 * Comptroller checks (pause, listing, caps, liquidity, oracle, Prime) reach the market only as a hook revert,
 * modelled by `hookRevertsG`. Caller checks are in VTokenAccess.spec.
 */

using ERC20Standard as token;

methods {
    function token.balanceOf(address) external returns (uint256) envfree;
    function token.allowance(address, address) external returns (uint256) envfree;

    // The collateral market of a liquidation. When it is this market the calls read this market; `accrueInterest`
    // then changes nothing and returns 0, since the liquidation accrued this market first (VToken.sol:1168).
    // Another market may revert on `accrueInterest`, answers any value, and changes nothing here.
    function _.accrueInterest() external => collateralAccrueCVL(calledContract) expect uint256;
    function _.accrualBlockNumber() external => collateralAccrualBlockCVL(calledContract) expect uint256;
    // Also reached by the market's reads of its underlying, which get the token's real balance
    function _.balanceOf(address a) external => balanceOfCVL(calledContract, a) expect uint256;
}

persistent ghost bool collateralRevertsG;

function collateralAccrueCVL(address c) returns uint256 {
    if (c != currentContract && collateralRevertsG) {
        revert("collateral accrual failed");
    }
    return 0;
}

function collateralAccrualBlockCVL(address c) returns uint256 {
    if (c == currentContract) {
        return accrualBlockNumber();
    }
    uint256 any;
    return any;
}

function balanceOfCVL(address c, address a) returns uint256 {
    if (c == currentContract) {
        return accountTokensOf(a);
    }
    if (c == token) {
        return token.balanceOf(a);
    }
    uint256 any;
    return any;
}

definition BOUND() returns mathint = 2^128;

/// The payer cannot cover `amount` with the standard token: too little balance or allowance for the market
definition cannotPay(address payer, mathint amount) returns bool =
    to_mathint(token.balanceOf(payer)) < amount ||
    (token.allowance(payer, currentContract) != max_uint256 && to_mathint(token.allowance(payer, currentContract)) < amount);

/// Market state where no amount can overflow and the exchange rate is computable
function requireNoMathError() {
    require to_mathint(totalSupply()) < BOUND() && to_mathint(internalCash()) < BOUND();
    require to_mathint(totalBorrows()) < BOUND() && to_mathint(totalReserves()) < BOUND();
    require to_mathint(badDebt()) < BOUND() && to_mathint(underlyingBalance()) < BOUND();
    require initialExchangeRate() > 0 && to_mathint(initialExchangeRate()) < BOUND();
    require to_mathint(borrowIndex()) < BOUND();
    // Backed by `cashCoversReserves` (VTokenAccounting.spec)
    require backingOf() >= 0;
    // A zero rate is the documented division failure; this removes only that state
    require rateOf() > 0;
    // Backed by `internalCashAtMostBalance` (VTokenCash.spec)
    require internalCash() <= underlyingBalance();
}

/* ---------- reentry ---------- */

/// Functions that take the guard, directly or through an internal call (`_liquidateBorrow`, `exchangeRateCurrent`)
definition takesGuard(method f) returns bool = f.contract == currentContract && (
    isGuarded(f) ||
    f.selector == sig:liquidateBorrow(address, uint256, address).selector ||
    f.selector == sig:forceLiquidateBorrow(address, address, uint256, address, bool).selector ||
    f.selector == sig:balanceOfUnderlying(address).selector);

/// While a guarded call runs, every function that takes the guard reverts
rule guardedEntryCannotBeReentered(env e, method f, calldataarg args) filtered { f -> takesGuard(f) } {
    require !notEntered();
    f@withrevert(e, args);
    assert lastReverted;
}

rule guardedEntrySatisfy(env e, method f, calldataarg args) filtered { f -> takesGuard(f) } {
    require notEntered();
    f@withrevert(e, args);
    satisfy !lastReverted;
}

/// Every guarded call releases the guard when it returns
rule guardReleasedAfterCall(env e, method f, calldataarg args) filtered { f -> takesGuard(f) } {
    require notEntered();
    f(e, args);
    assert notEntered();
}

/// `borrowBehalf` has no guard, so it can run inside a guarded call. What holds: it leaves the guard as it found
/// it, still needs the delegate approval (`behalfNeedsApprovedDelegate`) and the Comptroller borrow check, and writes
/// the new debt before sending the tokens (VToken.sol:1078-1087)
rule borrowBehalfKeepsGuardState(env e, address borrower, uint256 amount) {
    bool entered0 = notEntered();
    borrowBehalf(e, borrower, amount);
    assert notEntered() == entered0;
}

rule borrowBehalfRunsWhileEnteredSatisfy(env e, address borrower, uint256 amount) {
    require !notEntered();
    borrowBehalf@withrevert(e, borrower, amount);
    satisfy !lastReverted;
}

/// `accrueInterest` has no guard. What holds: every guarded action that can make an outside call accrues first,
/// so inside it the market is accrued in this block, and `accrueInterest` then changes nothing
rule accrueInterestWhenAccruedChangesNothing(env e) {
    requireAccrued(e);
    storage before = lastStorage;
    accrueInterest(e);
    assert lastStorage[currentContract] == before[currentContract];
}

rule accrueInterestWhenAccruedSatisfy(env e) {
    requireAccrued(e);
    require !notEntered();
    accrueInterest@withrevert(e);
    satisfy !lastReverted;
}

/// `balanceOfUnderlying` has no guard of its own but takes it through `exchangeRateCurrent`; covered by
/// `guardedEntryCannotBeReentered`

/* ---------- accrual ---------- */

/// `accrueInterest` reverts on a stale market when the model's borrow rate is above the cap
rule accrueRevertsOnRateCap(env e) {
    require !isTimeBased();
    uint256 rate = borrowRateG(internalCash(), totalBorrows(), totalReserves(), badDebt());
    bool stale = accrualBlockNumber() != e.block.number;
    uint256 cap = maxBorrowRate();
    accrueInterest@withrevert(e);
    assert stale && rate > cap => lastReverted;
}

rule accrueRevertsOnRateCapSatisfy(env e) {
    require !isTimeBased();
    bool stale = accrualBlockNumber() != e.block.number;
    accrueInterest@withrevert(e);
    satisfy !lastReverted && stale;
}

/* ---------- mint ---------- */

/// `mint` and `mintBehalf` revert when the Comptroller rejects, the guard is held, value is sent, the minter is 0
/// (Behalf), or the token transfer fails
rule mintFailsAsDocumented(env e, address minter, uint256 amount, bool behalf) {
    requireAccrued(e);
    address s = e.msg.sender;
    bool documented = hookRevertsG[0] || hookRevertsG[7] || !notEntered() || e.msg.value != 0 ||
        cannotPay(s, amount) || (behalf && minter == 0);
    if (behalf) {
        mintBehalf@withrevert(e, minter, amount);
    } else {
        mint@withrevert(e, amount);
    }
    assert documented => lastReverted;
}

rule mintFailsAsDocumentedSatisfy(env e, address minter, uint256 amount, bool behalf) {
    requireAccrued(e);
    if (behalf) {
        mintBehalf@withrevert(e, minter, amount);
    } else {
        mint@withrevert(e, amount);
    }
    satisfy !lastReverted && amount > 0;
}

/// Outside the documented mint failures, on a market where no amount can overflow
function requireMintAllowed(env e, address minter, uint256 amount, bool behalf) {
    requireAccrued(e);
    requireNoMathError();
    requireOutsideCaller(e);
    address s = e.msg.sender;
    if (!behalf) {
        require minter == s;
    }
    require !hookRevertsG[0] && !hookRevertsG[7] && notEntered() && e.msg.value == 0;
    require !cannotPay(s, amount) && (behalf => minter != 0);
    require to_mathint(amount) < BOUND() && to_mathint(accountTokensOf(minter)) < BOUND();
}

/// `mint` and `mintBehalf` succeed outside the documented conditions
rule mintSucceedsOtherwise(env e, address minter, uint256 amount, bool behalf) {
    requireMintAllowed(e, minter, amount, behalf);
    if (behalf) {
        mintBehalf@withrevert(e, minter, amount);
    } else {
        mint@withrevert(e, amount);
    }
    assert !lastReverted;
}

rule mintSucceedsOtherwiseSatisfy(env e, address minter, uint256 amount, bool behalf) {
    requireMintAllowed(e, minter, amount, behalf);
    if (behalf) {
        mintBehalf@withrevert(e, minter, amount);
    } else {
        mint@withrevert(e, amount);
    }
    satisfy !lastReverted && amount > 0 && (behalf => minter != e.msg.sender);
}

/* ---------- redeem ---------- */

/// `redeem` reverts when the Comptroller rejects, the guard is held, value is sent, the redeemer lacks the
/// vTokens, the payout rounds to 0, or the cash above reserves is short
rule redeemFailsAsDocumented(env e, uint256 tokens) {
    requireAccrued(e);
    address s = e.msg.sender;
    uint256 rate = exchangeRateStored();
    mathint paid = rate * tokens / 10^18;
    bool documented = hookRevertsG[1] || hookRevertsG[8] || !notEntered() || e.msg.value != 0 ||
        tokens > accountTokensOf(s) || paid == 0 || to_mathint(internalCash()) < totalReserves() + paid;
    redeem@withrevert(e, tokens);
    assert documented => lastReverted;
}

rule redeemFailsAsDocumentedSatisfy(env e, uint256 tokens) {
    requireAccrued(e);
    redeem@withrevert(e, tokens);
    satisfy !lastReverted;
}

/// Outside the documented redeem failures, on a market where no amount can overflow. Behalf adds the delegate check.
function requireRedeemAllowed(env e, address redeemer, uint256 tokens, bool behalf) {
    requireAccrued(e);
    requireNoMathError();
    requireOutsideCaller(e);
    address s = e.msg.sender;
    if (!behalf) {
        require redeemer == s;
    }
    uint256 rate = exchangeRateStored();
    mathint paid = rate * tokens / 10^18;
    require !hookRevertsG[1] && !hookRevertsG[8] && notEntered() && e.msg.value == 0;
    require behalf => approvedDelegateG[redeemer][s];
    require tokens <= accountTokensOf(redeemer) && paid > 0 && to_mathint(internalCash()) >= totalReserves() + paid;
    // Backed by `totalSupplyIsSumOfBalances` (VTokenAccounting.spec): one balance is at most the supply
    require accountTokensOf(redeemer) <= totalSupply();
    require to_mathint(token.balanceOf(s)) < BOUND();
}

/// `redeem` and `redeemBehalf` succeed outside the documented conditions
rule redeemSucceedsOtherwise(env e, address redeemer, uint256 tokens, bool behalf) {
    requireRedeemAllowed(e, redeemer, tokens, behalf);
    if (behalf) {
        redeemBehalf@withrevert(e, redeemer, tokens);
    } else {
        redeem@withrevert(e, tokens);
    }
    assert !lastReverted;
}

rule redeemSucceedsOtherwiseSatisfy(env e, address redeemer, uint256 tokens, bool behalf) {
    requireRedeemAllowed(e, redeemer, tokens, behalf);
    if (behalf) {
        redeemBehalf@withrevert(e, redeemer, tokens);
    } else {
        redeem@withrevert(e, tokens);
    }
    satisfy !lastReverted && tokens > 0 && (behalf => redeemer != e.msg.sender);
}

/// `redeemUnderlying` and its Behalf version revert when the cash above reserves is below the amount asked (the
/// payout is at least the amount asked, `redeemUnderlyingRoundsUp`)
rule redeemUnderlyingFailsOnShortCash(env e, address redeemer, uint256 amount, bool behalf) {
    requireAccrued(e);
    bool short = to_mathint(internalCash()) < totalReserves() + amount;
    if (behalf) {
        redeemUnderlyingBehalf@withrevert(e, redeemer, amount);
    } else {
        redeemUnderlying@withrevert(e, amount);
    }
    assert short => lastReverted;
}

rule redeemUnderlyingFailsOnShortCashSatisfy(env e, address redeemer, uint256 amount, bool behalf) {
    requireAccrued(e);
    if (behalf) {
        redeemUnderlyingBehalf@withrevert(e, redeemer, amount);
    } else {
        redeemUnderlying@withrevert(e, amount);
    }
    satisfy !lastReverted && amount > 0;
}

/// The Comptroller redeem check also blocks `redeemBehalf`, `redeemUnderlying` and `redeemUnderlyingBehalf`
rule redeemVariantsFailOnHook(env e, address redeemer, uint256 amount, bool behalf, bool underlying) {
    require behalf || underlying;
    bool rejected = hookRevertsG[1];
    if (underlying && behalf) {
        redeemUnderlyingBehalf@withrevert(e, redeemer, amount);
    } else if (underlying) {
        redeemUnderlying@withrevert(e, amount);
    } else {
        redeemBehalf@withrevert(e, redeemer, amount);
    }
    assert rejected => lastReverted;
}

rule redeemVariantsFailOnHookSatisfy(env e, address redeemer, uint256 amount, bool behalf, bool underlying) {
    require behalf || underlying;
    requireAccrued(e);
    if (underlying && behalf) {
        redeemUnderlyingBehalf@withrevert(e, redeemer, amount);
    } else if (underlying) {
        redeemUnderlying@withrevert(e, amount);
    } else {
        redeemBehalf@withrevert(e, redeemer, amount);
    }
    satisfy !lastReverted && amount > 0;
}

/// Outside the documented failures of `redeemUnderlying`, on a market where no amount can overflow. The vTokens
/// burned are `amount * 1e18 / rate` rounded up, and the payout is `rate * burned / 1e18` (VToken.sol:992-999).
function requireRedeemUnderlyingAllowed(env e, address redeemer, uint256 amount, bool behalf) {
    requireAccrued(e);
    requireNoMathError();
    requireOutsideCaller(e);
    address s = e.msg.sender;
    if (!behalf) {
        require redeemer == s;
    }
    uint256 rate = exchangeRateStored();
    mathint floorTokens = amount * 10^18 / rate;
    mathint back = floorTokens * rate / 10^18;
    mathint burned = (back != 0 && back != to_mathint(amount)) ? floorTokens + 1 : floorTokens;
    mathint paid = rate * burned / 10^18;
    require !hookRevertsG[1] && !hookRevertsG[8] && notEntered() && e.msg.value == 0;
    require behalf => approvedDelegateG[redeemer][s];
    require burned <= to_mathint(accountTokensOf(redeemer)) && paid > 0;
    require to_mathint(internalCash()) >= totalReserves() + paid;
    // Backed by `totalSupplyIsSumOfBalances` (VTokenAccounting.spec): one balance is at most the supply
    require accountTokensOf(redeemer) <= totalSupply();
    require to_mathint(amount) < BOUND() && to_mathint(token.balanceOf(s)) < BOUND();
}

/// `redeemUnderlying` and `redeemUnderlyingBehalf` succeed outside the documented conditions
rule redeemUnderlyingSucceedsOtherwise(env e, address redeemer, uint256 amount, bool behalf) {
    requireRedeemUnderlyingAllowed(e, redeemer, amount, behalf);
    if (behalf) {
        redeemUnderlyingBehalf@withrevert(e, redeemer, amount);
    } else {
        redeemUnderlying@withrevert(e, amount);
    }
    assert !lastReverted;
}

rule redeemUnderlyingSucceedsOtherwiseSatisfy(env e, address redeemer, uint256 amount, bool behalf) {
    requireRedeemUnderlyingAllowed(e, redeemer, amount, behalf);
    if (behalf) {
        redeemUnderlyingBehalf@withrevert(e, redeemer, amount);
    } else {
        redeemUnderlying@withrevert(e, amount);
    }
    satisfy !lastReverted && amount > 0 && (behalf => redeemer != e.msg.sender);
}

/* ---------- borrow ---------- */

/// `borrow` and `borrowBehalf` revert when the Comptroller rejects, value is sent, the cash above reserves is
/// short, or (plain `borrow` only) the guard is held
rule borrowFailsAsDocumented(env e, address borrower, uint256 amount, bool behalf) {
    requireAccrued(e);
    bool documented = hookRevertsG[2] || hookRevertsG[9] || e.msg.value != 0 ||
        to_mathint(internalCash()) < totalReserves() + amount || (!behalf && !notEntered());
    if (behalf) {
        borrowBehalf@withrevert(e, borrower, amount);
    } else {
        borrow@withrevert(e, amount);
    }
    assert documented => lastReverted;
}

rule borrowFailsAsDocumentedSatisfy(env e, address borrower, uint256 amount, bool behalf) {
    requireAccrued(e);
    if (behalf) {
        borrowBehalf@withrevert(e, borrower, amount);
    } else {
        borrow@withrevert(e, amount);
    }
    satisfy !lastReverted && amount > 0;
}

/// Outside the documented borrow failures, on a market where no amount can overflow. `borrowBehalf` takes no
/// guard and adds the delegate check.
function requireBorrowAllowed(env e, address borrower, uint256 amount, bool behalf) {
    requireAccrued(e);
    requireNoMathError();
    requireOutsideCaller(e);
    address s = e.msg.sender;
    if (!behalf) {
        require borrower == s;
    }
    require !hookRevertsG[2] && !hookRevertsG[9] && e.msg.value == 0;
    require (!behalf => notEntered()) && (behalf => approvedDelegateG[borrower][s]);
    require to_mathint(internalCash()) >= totalReserves() + amount;
    // Backed by `interestIndexValid` and `requireInitialized` (VTokenAccounting.spec)
    require borrowPrincipalOf(borrower) != 0 =>
        borrowInterestIndexOf(borrower) != 0 && borrowInterestIndexOf(borrower) <= borrowIndex();
    require to_mathint(borrowPrincipalOf(borrower)) < BOUND() && to_mathint(token.balanceOf(s)) < BOUND();
}

/// `borrow` and `borrowBehalf` succeed outside the documented conditions
rule borrowSucceedsOtherwise(env e, address borrower, uint256 amount, bool behalf) {
    requireBorrowAllowed(e, borrower, amount, behalf);
    if (behalf) {
        borrowBehalf@withrevert(e, borrower, amount);
    } else {
        borrow@withrevert(e, amount);
    }
    assert !lastReverted;
}

rule borrowSucceedsOtherwiseSatisfy(env e, address borrower, uint256 amount, bool behalf) {
    requireBorrowAllowed(e, borrower, amount, behalf);
    if (behalf) {
        borrowBehalf@withrevert(e, borrower, amount);
    } else {
        borrow@withrevert(e, amount);
    }
    satisfy !lastReverted && amount > 0 && (behalf => borrower != e.msg.sender);
}

/* ---------- repay ---------- */

/// `repayBorrow` and `repayBorrowBehalf` revert when the Comptroller rejects, the guard is held, value is sent, or
/// the payer cannot cover the amount due (the smaller of the amount and the debt)
rule repayFailsAsDocumented(env e, address borrower, uint256 amount, bool behalf) {
    requireAccrued(e);
    if (!behalf) {
        require borrower == e.msg.sender;
    }
    uint256 debt = borrowBalanceStored(borrower);
    mathint due = amount < debt ? amount : debt;
    bool documented = hookRevertsG[3] || hookRevertsG[10] || !notEntered() || e.msg.value != 0 ||
        cannotPay(e.msg.sender, due);
    if (behalf) {
        repayBorrowBehalf@withrevert(e, borrower, amount);
    } else {
        repayBorrow@withrevert(e, amount);
    }
    assert documented => lastReverted;
}

rule repayFailsAsDocumentedSatisfy(env e, address borrower, uint256 amount, bool behalf) {
    requireAccrued(e);
    if (!behalf) {
        require borrower == e.msg.sender;
    }
    if (behalf) {
        repayBorrowBehalf@withrevert(e, borrower, amount);
    } else {
        repayBorrow@withrevert(e, amount);
    }
    satisfy !lastReverted && amount > 0;
}

/// Outside the documented repay failures, on a market where no amount can overflow
function requireRepayAllowed(env e, address borrower, uint256 amount, bool behalf) {
    requireAccrued(e);
    requireNoMathError();
    requireOutsideCaller(e);
    address s = e.msg.sender;
    if (!behalf) {
        require borrower == s;
    }
    require !hookRevertsG[3] && !hookRevertsG[10] && notEntered() && e.msg.value == 0;
    // Backed by `interestIndexValid` and `requireInitialized` (VTokenAccounting.spec)
    require borrowPrincipalOf(borrower) != 0 =>
        borrowInterestIndexOf(borrower) != 0 && borrowInterestIndexOf(borrower) <= borrowIndex();
    require to_mathint(borrowPrincipalOf(borrower)) < BOUND();
    uint256 debt = borrowBalanceStored(borrower);
    // Assumed: rounding can leave one account's debt 1 wei above total borrows, and a full repay
    // then underflows at VToken.sol:1135 (known Low). Rules using this cover every other case.
    require debt <= totalBorrows();
    mathint due = amount < debt ? amount : debt;
    require !cannotPay(s, due);
}

/// `repayBorrow` and `repayBorrowBehalf` succeed outside the documented conditions
rule repaySucceedsOtherwise(env e, address borrower, uint256 amount, bool behalf) {
    requireRepayAllowed(e, borrower, amount, behalf);
    if (behalf) {
        repayBorrowBehalf@withrevert(e, borrower, amount);
    } else {
        repayBorrow@withrevert(e, amount);
    }
    assert !lastReverted;
}

rule repaySucceedsOtherwiseSatisfy(env e, address borrower, uint256 amount, bool behalf) {
    requireRepayAllowed(e, borrower, amount, behalf);
    uint256 debt = borrowBalanceStored(borrower);
    if (behalf) {
        repayBorrowBehalf@withrevert(e, borrower, amount);
    } else {
        repayBorrow@withrevert(e, amount);
    }
    satisfy !lastReverted && debt > 0 && amount > 0 && (behalf => borrower != e.msg.sender);
}

/* ---------- liquidation ---------- */

/// `liquidateBorrow` reverts when the liquidator is the borrower, the amount is 0 or the maximum, the Comptroller
/// rejects, the guard is held, or value is sent
rule liquidateFailsAsDocumented(env e, address borrower, uint256 amount, address collateral) {
    requireAccrued(e);
    bool documented = borrower == e.msg.sender || amount == 0 || amount == max_uint256 || hookRevertsG[4] ||
        !notEntered() || e.msg.value != 0;
    liquidateBorrow@withrevert(e, borrower, amount, collateral);
    assert documented => lastReverted;
}

rule liquidateFailsAsDocumentedSatisfy(env e, address borrower, uint256 amount, address collateral) {
    requireAccrued(e);
    liquidateBorrow@withrevert(e, borrower, amount, collateral);
    satisfy !lastReverted;
}

/// Outside the documented liquidation failures, with this market as its own collateral (a seize on another market is
/// summarized in this setup), on a market where no amount can overflow. Returns the amount repaid.
function requireLiquidateAllowed(env e, address borrower, uint256 amount, address collateral) returns mathint {
    requireAccrued(e);
    requireNoMathError();
    requireOutsideCaller(e);
    address s = e.msg.sender;
    require collateral == currentContract;
    require notEntered() && e.msg.value == 0;
    require !hookRevertsG[4] && !hookRevertsG[11] && !hookRevertsG[3] && !hookRevertsG[10];
    require !hookRevertsG[5] && !hookRevertsG[12];
    require borrower != s && amount != 0 && amount != max_uint256;

    // Repay part, as `repaySucceedsOtherwise`
    // Backed by `interestIndexValid` and `requireInitialized` (VTokenAccounting.spec)
    require borrowPrincipalOf(borrower) != 0 =>
        borrowInterestIndexOf(borrower) != 0 && borrowInterestIndexOf(borrower) <= borrowIndex();
    require to_mathint(borrowPrincipalOf(borrower)) < BOUND();
    uint256 debt = borrowBalanceStored(borrower);
    // Assumed: see `requireRepayAllowed`
    require debt <= totalBorrows();
    mathint due = amount < debt ? amount : debt;
    require !cannotPay(s, due);

    // Seize amount as the Comptroller computes it (`seizeTokensCVL`): a zero price or an overflow reverts there.
    // The repay keeps cash + borrows, so the exchange rate is the same during the seize.
    uint256 rate = exchangeRateStored();
    uint256 price = spotPriceG[currentContract];
    uint256 incentive = incentiveG[currentContract];
    mathint numerator = due * incentive * price;
    mathint denominator = price * rate;
    require price != 0 && numerator <= max_uint256 && denominator <= max_uint256;
    mathint seized = numerator / denominator;
    require seized <= to_mathint(accountTokensOf(borrower));

    // Seize part, as `seizeNotRejectedByReserve` (VTokenPSR.spec)
    // `setProtocolSeizeShare` keeps share + 1e18 <= incentive (VToken.sol:475)
    uint256 share = protocolSeizeShareMantissa();
    require share + 10^18 <= to_mathint(incentive) && to_mathint(incentive) < BOUND();
    // Backed by `totalSupplyIsSumOfBalances` (VTokenAccounting.spec): two balances together are at most the supply
    require accountTokensOf(borrower) + accountTokensOf(s) <= to_mathint(totalSupply());
    // The protocol cut, as `_seize` computes it (VToken.sol:1294-1298), fits in the tracked cash after the repay
    mathint protocolTokens = (seized * share / 10^18) * 10^18 / incentive;
    mathint protocolAmount = rate * protocolTokens / 10^18;
    require protocolAmount <= internalCash() + due;
    require to_mathint(token.balanceOf(protocolShareReserve())) < BOUND();
    return due;
}

// `liquidateBorrow` with this market as collateral succeeds outside the documented conditions, split into four
// cases that together cover every input: partial or full repay, with or without the protocol cut.

rule liquidateBorrowSucceedsPartialNoCut(env e, address borrower, uint256 amount, address collateral) {
    mathint due = requireLiquidateAllowed(e, borrower, amount, collateral);
    require amount < borrowBalanceStored(borrower);
    require protocolSeizeShareMantissa() == 0;
    liquidateBorrow@withrevert(e, borrower, amount, collateral);
    assert !lastReverted;
}

rule liquidateBorrowSucceedsPartialNoCutSatisfy(env e, address borrower, uint256 amount, address collateral) {
    mathint due = requireLiquidateAllowed(e, borrower, amount, collateral);
    require amount < borrowBalanceStored(borrower);
    require protocolSeizeShareMantissa() == 0;
    liquidateBorrow@withrevert(e, borrower, amount, collateral);
    satisfy !lastReverted && due > 0;
}

rule liquidateBorrowSucceedsPartialWithCut(env e, address borrower, uint256 amount, address collateral) {
    mathint due = requireLiquidateAllowed(e, borrower, amount, collateral);
    require amount < borrowBalanceStored(borrower);
    require protocolSeizeShareMantissa() > 0;
    liquidateBorrow@withrevert(e, borrower, amount, collateral);
    assert !lastReverted;
}

rule liquidateBorrowSucceedsPartialWithCutSatisfy(env e, address borrower, uint256 amount, address collateral) {
    mathint due = requireLiquidateAllowed(e, borrower, amount, collateral);
    require amount < borrowBalanceStored(borrower);
    require protocolSeizeShareMantissa() > 0;
    liquidateBorrow@withrevert(e, borrower, amount, collateral);
    satisfy !lastReverted && due > 0;
}

rule liquidateBorrowSucceedsFullNoCut(env e, address borrower, uint256 amount, address collateral) {
    mathint due = requireLiquidateAllowed(e, borrower, amount, collateral);
    require amount >= borrowBalanceStored(borrower);
    require protocolSeizeShareMantissa() == 0;
    liquidateBorrow@withrevert(e, borrower, amount, collateral);
    assert !lastReverted;
}

rule liquidateBorrowSucceedsFullNoCutSatisfy(env e, address borrower, uint256 amount, address collateral) {
    mathint due = requireLiquidateAllowed(e, borrower, amount, collateral);
    require amount >= borrowBalanceStored(borrower);
    require protocolSeizeShareMantissa() == 0;
    liquidateBorrow@withrevert(e, borrower, amount, collateral);
    satisfy !lastReverted && due > 0;
}

rule liquidateBorrowSucceedsFullWithCut(env e, address borrower, uint256 amount, address collateral) {
    mathint due = requireLiquidateAllowed(e, borrower, amount, collateral);
    require amount >= borrowBalanceStored(borrower);
    require protocolSeizeShareMantissa() > 0;
    liquidateBorrow@withrevert(e, borrower, amount, collateral);
    assert !lastReverted;
}

rule liquidateBorrowSucceedsFullWithCutSatisfy(env e, address borrower, uint256 amount, address collateral) {
    mathint due = requireLiquidateAllowed(e, borrower, amount, collateral);
    require amount >= borrowBalanceStored(borrower);
    require protocolSeizeShareMantissa() > 0;
    liquidateBorrow@withrevert(e, borrower, amount, collateral);
    satisfy !lastReverted && due > 0;
}

/// `seize` reverts when the liquidator is the borrower, the Comptroller rejects, the guard is held, value is sent,
/// or the borrower lacks the vTokens. That it succeeds otherwise is `seizeNotRejectedByReserve` (VTokenPSR.spec).
rule seizeFailsAsDocumented(env e, address liquidator, address borrower, uint256 tokens) {
    bool documented = liquidator == borrower || hookRevertsG[5] || hookRevertsG[12] || !notEntered() ||
        e.msg.value != 0 || tokens > accountTokensOf(borrower);
    seize@withrevert(e, liquidator, borrower, tokens);
    assert documented => lastReverted;
}

rule seizeFailsAsDocumentedSatisfy(env e, address liquidator, address borrower, uint256 tokens) {
    seize@withrevert(e, liquidator, borrower, tokens);
    satisfy !lastReverted && tokens > 0;
}

/* ---------- vToken transfers and approvals ---------- */

/// `transfer` and `transferFrom` revert on a transfer to oneself, a Comptroller rejection, a held guard, value
/// sent, too few vTokens, or (`transferFrom`) too little allowance
rule transferFailsAsDocumented(env e, address src, address dst, uint256 amount, bool viaFrom) {
    address s = e.msg.sender;
    if (!viaFrom) {
        require src == s;
    }
    uint256 allow = allowance(src, s);
    bool documented = src == dst || hookRevertsG[6] || hookRevertsG[13] || !notEntered() || e.msg.value != 0 ||
        amount > accountTokensOf(src) || (s != src && allow < amount);
    if (viaFrom) {
        transferFrom@withrevert(e, src, dst, amount);
    } else {
        transfer@withrevert(e, dst, amount);
    }
    assert documented => lastReverted;
}

rule transferFailsAsDocumentedSatisfy(env e, address src, address dst, uint256 amount, bool viaFrom) {
    if (!viaFrom) {
        require src == e.msg.sender;
    }
    if (viaFrom) {
        transferFrom@withrevert(e, src, dst, amount);
    } else {
        transfer@withrevert(e, dst, amount);
    }
    satisfy !lastReverted && amount > 0;
}

/// `transfer` succeeds outside the documented conditions
rule transferSucceedsOtherwise(env e, address dst, uint256 amount) {
    address s = e.msg.sender;
    require !hookRevertsG[6] && !hookRevertsG[13] && notEntered() && e.msg.value == 0;
    require s != dst && amount <= accountTokensOf(s);
    // Backed by `totalSupplyIsSumOfBalances`: two balances together are at most the supply
    require accountTokensOf(s) + accountTokensOf(dst) <= to_mathint(totalSupply());
    transfer@withrevert(e, dst, amount);
    assert !lastReverted;
}

rule transferSucceedsOtherwiseSatisfy(env e, address dst, uint256 amount) {
    require e.msg.sender != dst && amount <= accountTokensOf(e.msg.sender);
    transfer@withrevert(e, dst, amount);
    satisfy !lastReverted && amount > 0;
}

/// `transferFrom` by a spender succeeds outside the documented conditions
rule transferFromSucceedsOtherwise(env e, address src, address dst, uint256 amount) {
    address s = e.msg.sender;
    require !hookRevertsG[6] && !hookRevertsG[13] && notEntered() && e.msg.value == 0;
    require src != dst && amount <= accountTokensOf(src);
    require s == src || allowance(src, s) >= amount;
    // Backed by `totalSupplyIsSumOfBalances`: two balances together are at most the supply
    require accountTokensOf(src) + accountTokensOf(dst) <= to_mathint(totalSupply());
    transferFrom@withrevert(e, src, dst, amount);
    assert !lastReverted;
}

rule transferFromSucceedsOtherwiseSatisfy(env e, address src, address dst, uint256 amount) {
    require e.msg.sender != src && src != dst && amount <= accountTokensOf(src);
    transferFrom@withrevert(e, src, dst, amount);
    satisfy !lastReverted && amount > 0;
}

/// Approvals revert for the zero spender, and `decreaseAllowance` below zero reverts
rule approvalFailsAsDocumented(env e, address spender, uint256 amount, uint8 which) {
    uint256 allow = allowance(e.msg.sender, spender);
    bool documented = spender == 0 || e.msg.value != 0 || (which > 1 && amount > allow);
    if (which == 0) {
        approve@withrevert(e, spender, amount);
    } else if (which == 1) {
        increaseAllowance@withrevert(e, spender, amount);
    } else {
        decreaseAllowance@withrevert(e, spender, amount);
    }
    assert documented => lastReverted;
}

rule approvalFailsAsDocumentedSatisfy(env e, address spender, uint256 amount, uint8 which) {
    if (which == 0) {
        approve@withrevert(e, spender, amount);
    } else if (which == 1) {
        increaseAllowance@withrevert(e, spender, amount);
    } else {
        decreaseAllowance@withrevert(e, spender, amount);
    }
    satisfy !lastReverted && amount > 0;
}

/* ---------- reserves and bad debt ---------- */

/// `addReserves` reverts when the guard is held, value is sent, or the token transfer fails
rule addReservesFailsAsDocumented(env e, uint256 amount) {
    requireAccrued(e);
    bool documented = !notEntered() || e.msg.value != 0 || cannotPay(e.msg.sender, amount);
    addReserves@withrevert(e, amount);
    assert documented => lastReverted;
}

rule addReservesFailsAsDocumentedSatisfy(env e, uint256 amount) {
    requireAccrued(e);
    addReserves@withrevert(e, amount);
    satisfy !lastReverted && amount > 0;
}

/// `addReserves` succeeds outside the documented conditions, on a market where no amount can overflow
rule addReservesSucceedsOtherwise(env e, uint256 amount) {
    requireAccrued(e);
    requireNoMathError();
    requireOutsideCaller(e);
    require notEntered() && e.msg.value == 0 && !cannotPay(e.msg.sender, amount);
    require to_mathint(amount) < BOUND();
    addReserves@withrevert(e, amount);
    assert !lastReverted;
}

rule addReservesSucceedsOtherwiseSatisfy(env e, uint256 amount) {
    requireAccrued(e);
    requireNoMathError();
    requireOutsideCaller(e);
    require notEntered() && e.msg.value == 0 && !cannotPay(e.msg.sender, amount);
    require to_mathint(amount) < BOUND();
    addReserves@withrevert(e, amount);
    satisfy !lastReverted && amount > 0;
}

/// `reduceReserves`, when this block's accrual did not already send the reserves, reverts for an amount above the
/// reserves or above the cash
rule reduceReservesFailsAsDocumented(env e, uint256 amount) {
    requireAccrued(e);
    require reduceReservesBlockNumber() != e.block.number;
    bool documented = amount > 0 && (amount > totalReserves() || amount > internalCash());
    reduceReserves@withrevert(e, amount);
    assert documented => lastReverted;
}

rule reduceReservesFailsAsDocumentedSatisfy(env e, uint256 amount) {
    requireAccrued(e);
    require reduceReservesBlockNumber() != e.block.number;
    reduceReserves@withrevert(e, amount);
    satisfy !lastReverted && amount > 0;
}

/// Outside the documented `reduceReserves` failures: the guard, sent value, and (when this block's accrual did not
/// already send the reserves) an amount above the reserves or the cash
function requireReduceReservesAllowed(env e, uint256 amount) {
    requireAccrued(e);
    requireNoMathError();
    require notEntered() && e.msg.value == 0;
    require reduceReservesBlockNumber() == e.block.number || amount == 0 ||
        (amount <= totalReserves() && amount <= internalCash());
    require to_mathint(token.balanceOf(protocolShareReserve())) < BOUND();
}

/// `reduceReserves` succeeds outside the documented conditions
rule reduceReservesSucceedsOtherwise(env e, uint256 amount) {
    requireReduceReservesAllowed(e, amount);
    reduceReserves@withrevert(e, amount);
    assert !lastReverted;
}

rule reduceReservesSucceedsOtherwiseSatisfy(env e, uint256 amount) {
    requireReduceReservesAllowed(e, amount);
    bool sends = reduceReservesBlockNumber() != e.block.number;
    reduceReserves@withrevert(e, amount);
    satisfy !lastReverted && amount > 0 && sends;
}

/// `healBorrow` reverts when the amount received is more than the account's debt
rule healFailsOnOverRepay(env e, address payer, address borrower, uint256 amount) {
    requireOutsideCaller(e);
    // Standard token: the market receives exactly `amount`
    require payer != currentContract;
    bool documented = amount > borrowBalanceStored(borrower);
    healBorrow@withrevert(e, payer, borrower, amount);
    assert documented => lastReverted;
}

rule healFailsOnOverRepaySatisfy(env e, address payer, address borrower, uint256 amount) {
    healBorrow@withrevert(e, payer, borrower, amount);
    satisfy !lastReverted && amount > 0;
}

/// Outside the documented `healBorrow` failures: the guard, sent value, a caller other than the Comptroller, and for
/// a nonzero amount the Comptroller repay check and a payer who cannot cover it. No value can overflow.
function requireHealAllowed(env e, address payer, address borrower, uint256 amount) {
    require notEntered() && e.msg.value == 0 && e.msg.sender == comptroller();
    require amount != 0 => !hookRevertsG[3] && !cannotPay(payer, amount);
    require to_mathint(totalBorrows()) < BOUND() && to_mathint(badDebt()) < BOUND();
    require to_mathint(internalCash()) < BOUND() && to_mathint(underlyingBalance()) < BOUND();
    require to_mathint(borrowIndex()) < BOUND();
    // Backed by `interestIndexValid` and `requireInitialized` (VTokenAccounting.spec)
    require borrowPrincipalOf(borrower) != 0 =>
        borrowInterestIndexOf(borrower) != 0 && borrowInterestIndexOf(borrower) <= borrowIndex();
    require to_mathint(borrowPrincipalOf(borrower)) < BOUND();
    uint256 debt = borrowBalanceStored(borrower);
    // Assumed: rounding can leave one account's debt 1 wei above total borrows, and healing it
    // underflows at VToken.sol:572 or :587 (known Low). Rules using this cover every other case.
    require debt <= totalBorrows();
    require amount <= debt;
}

/// `healBorrow` succeeds outside the documented conditions
rule healBorrowSucceedsOtherwise(env e, address payer, address borrower, uint256 amount) {
    requireHealAllowed(e, payer, borrower, amount);
    healBorrow@withrevert(e, payer, borrower, amount);
    assert !lastReverted;
}

rule healBorrowSucceedsOtherwiseSatisfy(env e, address payer, address borrower, uint256 amount) {
    requireHealAllowed(e, payer, borrower, amount);
    uint256 debt = borrowBalanceStored(borrower);
    healBorrow@withrevert(e, payer, borrower, amount);
    satisfy !lastReverted && amount > 0 && to_mathint(debt) > to_mathint(amount);
}

/// `badDebtRecovered` reverts for more than the bad debt
rule badDebtRecoveredFailsAsDocumented(env e, uint256 amount) {
    bool documented = amount > badDebt();
    badDebtRecovered@withrevert(e, amount);
    assert documented => lastReverted;
}

rule badDebtRecoveredFailsAsDocumentedSatisfy(env e, uint256 amount) {
    badDebtRecovered@withrevert(e, amount);
    satisfy !lastReverted && amount > 0;
}

/// `badDebtRecovered` succeeds for the Shortfall contract, no value sent, and at most the bad debt
rule badDebtRecoveredSucceedsOtherwise(env e, uint256 amount) {
    require e.msg.value == 0 && e.msg.sender == shortfall() && amount <= badDebt();
    require to_mathint(internalCash()) < BOUND() && to_mathint(badDebt()) < BOUND();
    badDebtRecovered@withrevert(e, amount);
    assert !lastReverted;
}

rule badDebtRecoveredSucceedsOtherwiseSatisfy(env e, uint256 amount) {
    require e.msg.value == 0 && e.msg.sender == shortfall() && amount <= badDebt();
    require to_mathint(internalCash()) < BOUND() && to_mathint(badDebt()) < BOUND();
    badDebtRecovered@withrevert(e, amount);
    satisfy !lastReverted && amount > 0;
}

/* ---------- admin setters ---------- */

/// Setter bounds: reserve factor above 100%, seize share above incentive minus 100%, a zero reserve block delta,
/// a zero protocol share reserve or Shortfall address all revert
rule settersRejectBadValues(env e, method f, calldataarg args) filtered {
    f -> f.selector == sig:setReserveFactor(uint256).selector ||
         f.selector == sig:setProtocolSeizeShare(uint256).selector ||
         f.selector == sig:setReduceReservesBlockDelta(uint256).selector ||
         f.selector == sig:setProtocolShareReserve(address).selector ||
         f.selector == sig:setShortfallContract(address).selector
} {
    requireAccrued(e);
    uint256 value;
    address addr;
    bool documented;
    if (f.selector == sig:setReserveFactor(uint256).selector) {
        documented = value > 10^18;
        setReserveFactor@withrevert(e, value);
    } else if (f.selector == sig:setProtocolSeizeShare(uint256).selector) {
        documented = value + 10^18 > to_mathint(incentiveG[currentContract]);
        setProtocolSeizeShare@withrevert(e, value);
    } else if (f.selector == sig:setReduceReservesBlockDelta(uint256).selector) {
        documented = value == 0;
        setReduceReservesBlockDelta@withrevert(e, value);
    } else if (f.selector == sig:setProtocolShareReserve(address).selector) {
        documented = addr == 0;
        setProtocolShareReserve@withrevert(e, addr);
    } else {
        documented = addr == 0;
        setShortfallContract@withrevert(e, addr);
    }
    assert documented => lastReverted;
}

rule settersRejectBadValuesSatisfy(env e, method f, calldataarg args) filtered {
    f -> f.selector == sig:setReserveFactor(uint256).selector ||
         f.selector == sig:setProtocolSeizeShare(uint256).selector ||
         f.selector == sig:setReduceReservesBlockDelta(uint256).selector ||
         f.selector == sig:setProtocolShareReserve(address).selector ||
         f.selector == sig:setShortfallContract(address).selector
} {
    requireAccrued(e);
    f@withrevert(e, args);
    satisfy !lastReverted;
}
