import "VTokenCommon.spec";

/*
 * Tracked cash (`internalCash`), reserves, sweeps and the exact amounts of mint, redeem and repay.
 * Runs once per token model (one conf each). The spec names no token: it reads balances through the harness.
 */

methods {
    function underlyingAllowanceTo(address) external returns (uint256) envfree;
    // The collateral market of a liquidation (another market): may revert, changes nothing here. The catch-all in
    // the setup was not applied to these calls, so the Prover havocked every contract, the underlying included.
    // `liquidateBorrow` also calls `accrueInterest` on itself when it is its own collateral; the market has
    // already accrued in that block, so the call changes nothing.
    function _.accrueInterest() external => otherMarketCVL() expect uint256;
    function _.seize(address, address, uint256) external => otherMarketVoidCVL() expect void;
}

persistent ghost bool otherMarketRevertsG;

function otherMarketCVL() returns uint256 {
    if (otherMarketRevertsG) {
        revert("other market failed");
    }
    return 0;
}

function otherMarketVoidCVL() {
    if (otherMarketRevertsG) {
        revert("other market failed");
    }
}

/// `sweepToken` calls a token the Prover does not know, so it havocs every contract on that call, the underlying
/// included. A real token cannot move the market's underlying: the market approves no spender. `sweepToken` has
/// its own rule below (`sweepTokenNeverTakesUnderlying`).
definition isSweepToken(method f) returns bool = f.selector == sig:sweepToken(address).selector;

/// Calls that never move underlying: allowance and vToken transfers, ownership, and setters that do not accrue
definition neverMovesCash(method f) returns bool =
    f.selector == sig:approve(address, uint256).selector ||
    f.selector == sig:increaseAllowance(address, uint256).selector ||
    f.selector == sig:decreaseAllowance(address, uint256).selector ||
    f.selector == sig:transfer(address, uint256).selector ||
    f.selector == sig:transferFrom(address, address, uint256).selector ||
    f.selector == sig:acceptOwnership().selector ||
    f.selector == sig:renounceOwnership().selector ||
    f.selector == sig:transferOwnership(address).selector ||
    f.selector == sig:setProtocolSeizeShare(uint256).selector ||
    f.selector == sig:setReduceReservesBlockDelta(uint256).selector ||
    f.selector == sig:setAccessControlManager(address).selector ||
    f.selector == sig:setShortfallContract(address).selector ||
    f.selector == sig:setProtocolShareReserve(address).selector;

/* ---------- tracked cash never exceeds the real balance ---------- */

/// The tracked cash is never more than the underlying the market really holds
invariant internalCashAtMostBalance()
    internalCash() <= underlyingBalance()
    filtered { f -> !isSweepToken(f) }
    {
        preserved with (env e) {
            requireOutsideCaller(e);
            // The market never calls `approve` on its underlying (no approve in VToken.sol), so no spender can
            // move its tokens with `transferFrom`
            require underlyingAllowanceTo(e.msg.sender) == 0;
        }
        preserved badDebtRecovered(uint256 amount) with (env e) {
            requireOutsideCaller(e);
            // Shortfall sends the tokens first and reports the measured balance change (Shortfall.sol:243-248)
            require to_mathint(underlyingBalance()) >= internalCash() + amount;
        }
        // `initialize` runs only on an uninitialized market (VToken.sol:1573). A proxy is initialized in the same
        // transaction that deploys it, so it holds no tracked cash before.
        preserved initialize(
            address u, address c, address m, uint256 r, string n, string sym, uint8 d, address admin, address acm,
            VTokenInterface.RiskManagementInit risk, uint256 rf
        ) with (env e) {
            require internalCash() == 0;
        }
    }

rule internalCashAtMostBalanceSatisfy(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    mint(e, amount);
    satisfy internalCash() > 0 && internalCash() == underlyingBalance();
}

/* ---------- tracked cash moves only with real transfers ---------- */

/// Outside `syncCash` and `badDebtRecovered`, the tracked cash and the real balance change by the same amount:
/// a transfer in adds the measured balance change, a transfer out subtracts what leaves
rule internalCashMovesOnlyWithTransfers(env e, method f, calldataarg args) filtered {
    f -> !f.isView && f.contract == currentContract && !isSweepToken(f) &&
         f.selector != sig:syncCash().selector &&
         f.selector != sig:badDebtRecovered(uint256).selector &&
         // `initialize` replaces `underlying`; it runs only on an uninitialized market (VToken.sol:1573)
         !isInitialize(f)
} {
    requireOutsideCaller(e);
    // The protocol share reserve is a separate contract. A transfer out to the market itself would lower the
    // tracked cash and keep the balance.
    require protocolShareReserve() != currentContract;
    mathint cash0 = internalCash();
    mathint bal0 = underlyingBalance();
    f(e, args);
    assert internalCash() - cash0 == underlyingBalance() - bal0;
}

rule internalCashMovesOnlyWithTransfersSatisfy(env e, method f, calldataarg args) filtered {
    f -> !f.isView && f.contract == currentContract && !isSweepToken(f) && !neverMovesCash(f) &&
         f.selector != sig:syncCash().selector &&
         f.selector != sig:badDebtRecovered(uint256).selector &&
         !isInitialize(f)
} {
    mathint cash0 = internalCash();
    f(e, args);
    satisfy internalCash() != cash0;
}

/// `syncCash` runs only for an allowed caller and sets the tracked cash to the real balance
rule syncCashSetsBalance(env e) {
    bool allowed = aclAllowedG[e.msg.sender];
    syncCash@withrevert(e);
    bool reverted = lastReverted;
    assert !reverted => allowed && internalCash() == underlyingBalance();
}

rule syncCashSetsBalanceSatisfy(env e) {
    uint256 cash0 = internalCash();
    syncCash@withrevert(e);
    satisfy !lastReverted && internalCash() != cash0;
}

/* ---------- direct transfers to the market ---------- */

/// A token call by anyone but the market (a direct transfer to it, an approval) changes neither the tracked cash,
/// the vToken price, nor any account's vTokens or debt
rule donationChangesNothing(env e, method f, calldataarg args, address a) filtered {
    f -> !f.isView && f.contract != currentContract
} {
    requireOutsideCaller(e);
    uint256 cash0 = internalCash();
    mathint rate0 = rateOf();
    uint256 tokens0 = accountTokensOf(a);
    uint256 principal0 = borrowPrincipalOf(a);
    uint256 index0 = borrowInterestIndexOf(a);
    uint256 marketIndex0 = borrowIndex();
    f(e, args);
    assert internalCash() == cash0;
    assert rateOf() == rate0;
    assert accountTokensOf(a) == tokens0;
    assert borrowPrincipalOf(a) == principal0 && borrowInterestIndexOf(a) == index0 && borrowIndex() == marketIndex0;
}

rule donationChangesNothingSatisfy(env e, method f, calldataarg args) filtered {
    f -> f.contract != currentContract &&
         (f.selector == sig:transfer(address, uint256).selector ||
          f.selector == sig:transferFrom(address, address, uint256).selector)
} {
    requireOutsideCaller(e);
    uint256 bal0 = underlyingBalance();
    f(e, args);
    satisfy underlyingBalance() > bal0;
}

/* ---------- reserves ---------- */

/// Reserves leave only as a transfer to the protocol share reserve: with interest already accrued, a call that
/// lowers reserves lowers the tracked cash and the real balance by exactly that amount, and no other account
/// gains underlying
rule reservesLeaveOnlyToReserve(env e, method f, calldataarg args, address other) filtered {
    f -> !f.isView && f.contract == currentContract && !isInitialize(f)
} {
    requireOutsideCaller(e);
    requireAccrued(e);
    address psr = protocolShareReserve();
    require psr != currentContract;
    require other != psr && other != currentContract;
    mathint reserves0 = totalReserves();
    mathint cash0 = internalCash();
    mathint bal0 = underlyingBalance();
    mathint other0 = underlyingBalanceOf(other);
    f(e, args);
    mathint drop = reserves0 - totalReserves();
    assert drop > 0 => cash0 - internalCash() == drop && bal0 - underlyingBalance() == drop;
    assert drop > 0 => underlyingBalanceOf(other) == other0;
}

rule reservesLeaveOnlyToReserveSatisfy(env e, uint256 amount) {
    requireAccrued(e);
    require reduceReservesBlockNumber() != e.block.number;
    uint256 reserves0 = totalReserves();
    reduceReserves(e, amount);
    satisfy totalReserves() < reserves0;
}

/// The accrual's reserve move is exact: reserves end at the accrued reserves minus what was sent, and what was
/// sent is either nothing or all the accrued reserves, capped at the tracked cash (VToken.sol:886-893)
rule accrualReserveMoveExact(env e) {
    requireOutsideCaller(e);
    require !isTimeBased();
    address psr = protocolShareReserve();
    require psr != currentContract;
    uint256 block0 = accrualBlockNumber();
    require block0 < e.block.number;
    uint256 cash0 = internalCash();
    uint256 borrows0 = totalBorrows();
    uint256 reserves0 = totalReserves();
    uint256 rf = reserveFactorMantissa();
    mathint bal0 = underlyingBalance();
    mathint rate = borrowRateG(cash0, borrows0, reserves0, badDebt());

    accrueInterest(e);

    mathint interest = rate * (e.block.number - block0) * borrows0 / 10^18;
    mathint accrued = rf * interest / 10^18 + reserves0;
    mathint sent = cash0 - internalCash();
    mathint cap = accrued < to_mathint(cash0) ? accrued : to_mathint(cash0);
    assert to_mathint(totalReserves()) == accrued - sent;
    assert sent == 0 || sent == cap;
    assert bal0 - underlyingBalance() == sent;
}

rule accrualReserveMoveExactSatisfy(env e) {
    require !isTimeBased();
    uint256 cash0 = internalCash();
    accrueInterest(e);
    satisfy internalCash() < cash0;
}

/// `reduceReserves` lowers reserves and cash by exactly the amount asked, unless this block's accrual already sent
/// the reserves, in which case it does nothing more (VToken.sol:511)
rule reduceReservesExact(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    require protocolShareReserve() != currentContract;
    bool sentThisBlock = reduceReservesBlockNumber() == e.block.number;
    mathint reserves0 = totalReserves();
    mathint cash0 = internalCash();
    reduceReserves(e, amount);
    assert !sentThisBlock => reserves0 - totalReserves() == to_mathint(amount) && cash0 - internalCash() == to_mathint(amount);
    assert sentThisBlock => reserves0 == to_mathint(totalReserves()) && cash0 == to_mathint(internalCash());
}

rule reduceReservesExactSatisfy(env e, uint256 amount, bool sentThisBlock) {
    requireAccrued(e);
    require sentThisBlock == (reduceReservesBlockNumber() == e.block.number);
    reduceReserves(e, amount);
    satisfy amount > 0;
}

/// Borrowing and withdrawing never spend the reserves part of the cash
rule withdrawalsKeepReserves(env e, method f, calldataarg args) filtered {
    f -> f.selector == sig:borrow(uint256).selector ||
         f.selector == sig:borrowBehalf(address, uint256).selector ||
         f.selector == sig:redeem(uint256).selector ||
         f.selector == sig:redeemBehalf(address, uint256).selector ||
         f.selector == sig:redeemUnderlying(uint256).selector ||
         f.selector == sig:redeemUnderlyingBehalf(address, uint256).selector
} {
    requireOutsideCaller(e);
    requireAccrued(e);
    f(e, args);
    assert internalCash() >= totalReserves();
}

rule withdrawalsKeepReservesSatisfy(env e, method f, calldataarg args) filtered {
    f -> f.selector == sig:borrow(uint256).selector ||
         f.selector == sig:borrowBehalf(address, uint256).selector ||
         f.selector == sig:redeem(uint256).selector ||
         f.selector == sig:redeemBehalf(address, uint256).selector ||
         f.selector == sig:redeemUnderlying(uint256).selector ||
         f.selector == sig:redeemUnderlyingBehalf(address, uint256).selector
} {
    requireAccrued(e);
    uint256 cash0 = internalCash();
    f(e, args);
    satisfy totalReserves() > 0 && internalCash() < cash0;
}

/* ---------- sweep ---------- */

/// `sweepToken` runs only for the owner, never takes the market's own underlying, and leaves the tracked cash as it
/// was. The underlying balance is not checked: the call to the swept token is unknown to the Prover, which then
/// havocs every contract, the underlying included (see `isSweepToken`).
rule sweepTokenNeverTakesUnderlying(env e, address token) {
    address owner0 = owner();
    address underlying0 = underlying();
    uint256 cash0 = internalCash();
    sweepToken@withrevert(e, token);
    bool reverted = lastReverted;
    assert !reverted => e.msg.sender == owner0 && token != underlying0;
    assert !reverted => internalCash() == cash0;
}

rule sweepTokenSatisfy(env e, address token) {
    sweepToken@withrevert(e, token);
    satisfy !lastReverted;
}

/* ---------- exact amounts of mint, redeem, repay ---------- */

/// `mint` and `mintBehalf` mint the received amount divided by the stored rate, rounded down, to the minter only
rule mintExact(env e, address minter, uint256 amount, bool behalf, address other) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (!behalf) {
        require minter == e.msg.sender;
    }
    require other != minter;
    uint256 rate = exchangeRateStored();
    mathint cash0 = internalCash();
    mathint bal0 = underlyingBalance();
    mathint supply0 = totalSupply();
    mathint tokens0 = accountTokensOf(minter);
    uint256 otherTokens0 = accountTokensOf(other);
    uint256 otherPrincipal0 = borrowPrincipalOf(other);
    if (behalf) {
        mintBehalf(e, minter, amount);
    } else {
        mint(e, amount);
    }
    mathint received = internalCash() - cash0;
    mathint minted = totalSupply() - supply0;
    assert received == underlyingBalance() - bal0;
    assert minted == received * 10^18 / rate;
    assert accountTokensOf(minter) - tokens0 == minted;
    assert accountTokensOf(other) == otherTokens0 && borrowPrincipalOf(other) == otherPrincipal0;
}

rule mintExactSatisfy(env e, address minter, uint256 amount, bool behalf) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (!behalf) {
        require minter == e.msg.sender;
    }
    uint256 supply0 = totalSupply();
    if (behalf) {
        mintBehalf(e, minter, amount);
    } else {
        mint(e, amount);
    }
    satisfy totalSupply() > supply0 && (behalf => minter != e.msg.sender);
}

/// `redeem` and `redeemBehalf` burn exactly the vTokens asked from the redeemer and pay out those vTokens at the
/// stored rate, rounded down; no other account's vTokens or debt change
rule redeemExact(env e, address redeemer, uint256 tokens, bool behalf, address other) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (!behalf) {
        require redeemer == e.msg.sender;
    }
    require other != redeemer;
    uint256 rate = exchangeRateStored();
    mathint cash0 = internalCash();
    mathint bal0 = underlyingBalance();
    mathint tokens0 = accountTokensOf(redeemer);
    uint256 otherTokens0 = accountTokensOf(other);
    uint256 otherPrincipal0 = borrowPrincipalOf(other);
    if (behalf) {
        redeemBehalf(e, redeemer, tokens);
    } else {
        redeem(e, tokens);
    }
    mathint paid = rate * tokens / 10^18;
    assert tokens0 - accountTokensOf(redeemer) == to_mathint(tokens);
    assert cash0 - internalCash() == paid && bal0 - underlyingBalance() == paid;
    assert accountTokensOf(other) == otherTokens0 && borrowPrincipalOf(other) == otherPrincipal0;
}

rule redeemExactSatisfy(env e, address redeemer, uint256 tokens, bool behalf) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (!behalf) {
        require redeemer == e.msg.sender;
    }
    if (behalf) {
        redeemBehalf(e, redeemer, tokens);
    } else {
        redeem(e, tokens);
    }
    satisfy tokens > 0 && (behalf => redeemer != e.msg.sender);
}

/// `repayBorrow` and `repayBorrowBehalf` lower the borrower's debt and the total borrows by exactly the received
/// amount; no other account's debt or vTokens change
rule repayExact(env e, address borrower, uint256 amount, bool behalf, address other) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (!behalf) {
        require borrower == e.msg.sender;
    }
    require other != borrower;
    mathint cash0 = internalCash();
    mathint bal0 = underlyingBalance();
    mathint debt0 = borrowBalanceStored(borrower);
    mathint borrows0 = totalBorrows();
    uint256 otherTokens0 = accountTokensOf(other);
    uint256 otherPrincipal0 = borrowPrincipalOf(other);
    if (behalf) {
        repayBorrowBehalf(e, borrower, amount);
    } else {
        repayBorrow(e, amount);
    }
    mathint received = internalCash() - cash0;
    assert received == underlyingBalance() - bal0;
    assert debt0 - borrowBalanceStored(borrower) == received;
    assert borrows0 - totalBorrows() == received;
    assert accountTokensOf(other) == otherTokens0 && borrowPrincipalOf(other) == otherPrincipal0;
}

rule repayExactSatisfy(env e, address borrower, uint256 amount, bool behalf) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (!behalf) {
        require borrower == e.msg.sender;
    }
    uint256 debt0 = borrowBalanceStored(borrower);
    if (behalf) {
        repayBorrowBehalf(e, borrower, amount);
    } else {
        repayBorrow(e, amount);
    }
    satisfy borrowBalanceStored(borrower) < debt0 && (behalf => borrower != e.msg.sender);
}

/// `borrow` and `borrowBehalf` raise the borrower's debt and the total borrows by exactly the amount, and the market
/// pays exactly that amount out of its cash to the caller (the receiver in both). The caller gets at most the
/// amount, since a fee-on-transfer token takes its fee on the way. No other account's debt or vTokens change.
rule borrowExact(env e, address borrower, uint256 amount, bool behalf, address other) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (!behalf) {
        require borrower == e.msg.sender;
    }
    require other != borrower;
    address receiver = e.msg.sender;
    mathint cash0 = internalCash();
    mathint bal0 = underlyingBalance();
    mathint recv0 = underlyingBalanceOf(receiver);
    mathint debt0 = borrowBalanceStored(borrower);
    mathint borrows0 = totalBorrows();
    uint256 otherTokens0 = accountTokensOf(other);
    uint256 otherPrincipal0 = borrowPrincipalOf(other);
    if (behalf) {
        borrowBehalf(e, borrower, amount);
    } else {
        borrow(e, amount);
    }
    assert borrowBalanceStored(borrower) - debt0 == to_mathint(amount);
    assert totalBorrows() - borrows0 == to_mathint(amount);
    assert cash0 - internalCash() == to_mathint(amount);
    assert bal0 - underlyingBalance() == to_mathint(amount);
    mathint received = underlyingBalanceOf(receiver) - recv0;
    assert received >= 0 && received <= to_mathint(amount);
    assert accountTokensOf(other) == otherTokens0 && borrowPrincipalOf(other) == otherPrincipal0;
}

rule borrowExactSatisfy(env e, address borrower, uint256 amount, bool behalf) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (!behalf) {
        require borrower == e.msg.sender;
    }
    address receiver = e.msg.sender;
    uint256 recv0 = underlyingBalanceOf(receiver);
    if (behalf) {
        borrowBehalf(e, borrower, amount);
    } else {
        borrow(e, amount);
    }
    satisfy underlyingBalanceOf(receiver) > recv0 && (behalf => borrower != e.msg.sender);
}

/* ---------- protocol cut of a seize ---------- */

/// The protocol cut of a seize: protocolTokens = floor(floor(seizeTokens * share / 1e18) * 1e18 / incentive), worth
/// floor(rate * protocolTokens / 1e18) of underlying (VToken.sol:1294-1298)
function protocolCutOf(uint256 seizeTokens, uint256 rate, uint256 share, uint256 incentive) returns mathint {
    mathint protocolTokens = (seizeTokens * share / 10^18) * 10^18 / incentive;
    return rate * protocolTokens / 10^18;
}

/// `seize` takes the protocol cut out of the tracked cash and the market's balance, and leaves the reserves alone.
/// Holds for every token model.
rule seizeTakesProtocolCutFromCash(env e, address liquidator, address borrower, uint256 seizeTokens) {
    address psr = protocolShareReserve();
    // The protocol share reserve is a separate contract
    require psr != currentContract;
    uint256 rate = exchangeRateStored(); uint256 share = protocolSeizeShareMantissa();
    uint256 incentive = incentiveG[currentContract];
    mathint cash0 = internalCash();
    mathint bal0 = underlyingBalance();
    mathint reserves0 = totalReserves();
    seize(e, liquidator, borrower, seizeTokens);
    // A seize that went through divided by the incentive, so it is not zero
    mathint cut = protocolCutOf(seizeTokens, rate, share, incentive);
    assert cash0 - internalCash() == cut && bal0 - underlyingBalance() == cut;
    assert to_mathint(totalReserves()) == reserves0;
}

rule seizeTakesProtocolCutFromCashSatisfy(env e, address liquidator, address borrower, uint256 seizeTokens) {
    require protocolShareReserve() != currentContract;
    mathint cash0 = internalCash();
    seize(e, liquidator, borrower, seizeTokens);
    satisfy internalCash() < cash0;
}

/// `seize` sends exactly the protocol cut to the protocol share reserve. Not for fee-on-transfer tokens: a fee cuts
/// what arrives.
rule seizeSendsProtocolCutToReserve(env e, address liquidator, address borrower, uint256 seizeTokens) {
    address psr = protocolShareReserve();
    require psr != currentContract;
    uint256 rate = exchangeRateStored(); uint256 share = protocolSeizeShareMantissa();
    uint256 incentive = incentiveG[currentContract];
    mathint psrBal0 = underlyingBalanceOf(psr);
    seize(e, liquidator, borrower, seizeTokens);
    mathint cut = protocolCutOf(seizeTokens, rate, share, incentive);
    assert underlyingBalanceOf(psr) - psrBal0 == cut;
}

rule seizeSendsProtocolCutToReserveSatisfy(env e, address liquidator, address borrower, uint256 seizeTokens) {
    address psr = protocolShareReserve();
    require psr != currentContract;
    mathint psrBal0 = underlyingBalanceOf(psr);
    seize(e, liquidator, borrower, seizeTokens);
    satisfy underlyingBalanceOf(psr) > psrBal0;
}
