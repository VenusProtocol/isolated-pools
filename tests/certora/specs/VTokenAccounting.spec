import "VTokenCommon.spec";

/*
 * Market accounting: vToken supply, the borrow index, accrual, the exchange rate, and the exact effect of the user
 * actions on supply and debt. Standard token model; the token dependent amounts are in VTokenCash.spec.
 */

methods {
    // The collateral market of a liquidation (another market): may revert, changes nothing here. Without these the
    // Prover havocs every contract on the call. Same model as VTokenCash.spec.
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

/* ---------- supply ---------- */

/// Sum of `accountTokens` over all accounts. Persistent: the unknown token in `sweepToken` havocs every contract
/// except this market, which cannot change `accountTokens`, so the sum must survive that havoc.
persistent ghost mathint sumBalances {
    init_state axiom sumBalances == 0;
}

hook Sstore accountTokens[KEY address a] uint256 newBal (uint256 oldBal) {
    sumBalances = sumBalances + newBal - oldBal;
}

/// One balance is at most the sum of all balances, since every balance is nonnegative
hook Sload uint256 bal accountTokens[KEY address a] {
    require sumBalances >= to_mathint(bal);
}

/// `totalSupply` equals the sum of every account's vTokens
invariant totalSupplyIsSumOfBalances()
    to_mathint(totalSupply()) == sumBalances;

rule totalSupplyIsSumOfBalancesSatisfy(env e, uint256 amount) {
    requireInvariant totalSupplyIsSumOfBalances();
    mint(e, amount);
    satisfy totalSupply() > 0 && to_mathint(totalSupply()) == sumBalances;
}

/* ---------- borrow index ---------- */

/// `borrowIndex` is 0 only before `initialize`, which sets it to 1e18; from then on it is at least 1e18. Backs
/// `requireInitialized` in VTokenSetup.spec together with `borrowIndexNeverDecreases`.
invariant borrowIndexZeroOrAtLeastOne()
    borrowIndex() == 0 || borrowIndex() >= 10^18;

/// `initialize` sets the index to exactly 1e18, and runs only on a market whose index and accrual block are 0
rule initializeSetsBorrowIndexToOne(env e, method f, calldataarg args) filtered { f -> isInitialize(f) } {
    uint256 index0 = borrowIndex();
    uint256 block0 = accrualBlockNumber();
    f(e, args);
    assert index0 == 0 && block0 == 0;
    assert borrowIndex() == 10^18;
}

rule initializeSetsBorrowIndexToOneSatisfy(env e, method f, calldataarg args) filtered { f -> isInitialize(f) } {
    f(e, args);
    satisfy borrowIndex() == 10^18;
}

/// `borrowIndex` never decreases
rule borrowIndexNeverDecreases(env e, method f, calldataarg args) filtered {
    f -> !f.isView && f.contract == currentContract
} {
    uint256 before = borrowIndex();
    f(e, args);
    assert borrowIndex() >= before;
}

rule borrowIndexNeverDecreasesSatisfy(env e) {
    uint256 before = borrowIndex();
    accrueInterest(e);
    satisfy before >= 10^18 && borrowIndex() > before;
}

/// Accrual grows the borrow index and total borrows by the same interest factor, rate x blocks, as
/// `VToken.sol:866-874` computes it. Debt per account is principal x index / saved index, so a wrong index breaks it.
rule accrualIndexAndBorrowsExact(env e) {
    requireOutsideCaller(e);
    require !isTimeBased();
    uint256 block0 = accrualBlockNumber();
    require block0 < e.block.number;
    uint256 index0 = borrowIndex();
    uint256 borrows0 = totalBorrows();
    mathint rate = borrowRateG(internalCash(), borrows0, totalReserves(), badDebt());

    accrueInterest(e);

    mathint factor = rate * (e.block.number - block0);
    assert to_mathint(borrowIndex()) == index0 + factor * index0 / 10^18;
    assert to_mathint(totalBorrows()) == borrows0 + factor * borrows0 / 10^18;
    assert to_mathint(accrualBlockNumber()) == to_mathint(e.block.number);
}

rule accrualIndexAndBorrowsExactSatisfy(env e) {
    require !isTimeBased();
    require accrualBlockNumber() < e.block.number;
    uint256 index0 = borrowIndex();
    accrueInterest(e);
    satisfy index0 >= 10^18 && borrowIndex() > index0 && totalBorrows() > 0;
}

/// Every borrower with debt has a saved index that is at least 1e18 (a copy of the market index, which is) and not
/// above the market index
invariant interestIndexValid(address a)
    borrowPrincipalOf(a) != 0 => (borrowInterestIndexOf(a) >= 10^18 && borrowInterestIndexOf(a) <= borrowIndex())
    filtered { f -> f.contract == currentContract }
    {
        preserved with (env e) {
            // Backed by `borrowIndexZeroOrAtLeastOne` and `initializeSetsBorrowIndexToOne` (see VTokenSetup.spec)
            requireInitialized();
        }
        // `initialize` needs an index of 0, so the assumption above would make it vacuous. Not needed: with index 0
        // the pre-state forces principal(a) == 0, and `initialize` does not write `accountBorrows`.
        preserved initialize(
            address u, address c, address m, uint256 r, string n, string sym, uint8 d, address admin, address acm,
            VTokenInterface.RiskManagementInit risk, uint256 rf
        ) with (env e) {}
    }

rule interestIndexValidSatisfy(env e, uint256 amount) {
    requireInitialized();
    requireAccrued(e);
    borrow(e, amount);
    satisfy amount > 0 && borrowInterestIndexOf(e.msg.sender) == borrowIndex();
}

/* ---------- accrual block ---------- */

/// The last accrual block is never in the future and only moves forward
rule accrualBlockNumberMonotonic(env e, method f, calldataarg args) filtered {
    f -> !f.isView && f.contract == currentContract
} {
    require !isTimeBased();
    uint256 before = accrualBlockNumber();
    // Backed by this rule's own post-state, and by `block.number` only increasing
    require before <= e.block.number;
    f(e, args);
    assert accrualBlockNumber() >= before;
    assert accrualBlockNumber() <= e.block.number;
}

rule accrualBlockNumberMonotonicSatisfy(env e) {
    require !isTimeBased();
    uint256 before = accrualBlockNumber();
    require before <= e.block.number;
    accrueInterest(e);
    satisfy accrualBlockNumber() > before;
}

/// Every action that accrues first leaves the market accrued in the current block
rule actionsAccrueFirst(env e, method f, calldataarg args) filtered { f -> accruesFirst(f) } {
    require !isTimeBased();
    f(e, args);
    assert accrualBlockNumber() == e.block.number;
}

rule actionsAccrueFirstSatisfy(env e, method f, calldataarg args) filtered { f -> accruesFirst(f) } {
    require !isTimeBased();
    uint256 before = accrualBlockNumber();
    f(e, args);
    satisfy before < e.block.number;
}

/// The accrual inside an action may send reserves to the protocol share reserve
rule actionMaySendReservesSatisfy(env e, uint256 amount) {
    requireOutsideCaller(e);
    require !isTimeBased();
    address psr = protocolShareReserve();
    require psr != currentContract;
    uint256 psrBal0 = underlyingBalanceOf(psr);
    mint(e, amount);
    satisfy underlyingBalanceOf(psr) > psrBal0;
}

/* ---------- reserves and cash ---------- */

/// The reserve factor never exceeds 100%
invariant reserveFactorAtMostOne()
    reserveFactorMantissa() <= 10^18
    filtered { f -> f.contract == currentContract }

/// Cash plus borrows plus bad debt always covers the reserves, so the exchange rate is always computable
invariant cashCoversReserves()
    internalCash() + totalBorrows() + badDebt() >= to_mathint(totalReserves())
    filtered { f -> f.contract == currentContract }
    {
        preserved with (env e) {
            requireInvariant totalSupplyIsSumOfBalances();
            requireInvariant reserveFactorAtMostOne();
        }
        preserved syncCash() with (env e) {
            // Backed by `internalCashAtMostBalance` in VTokenCash.spec: syncCash never lowers the tracked cash
            require underlyingBalance() >= internalCash();
        }
    }

rule cashCoversReservesSatisfy(env e, uint256 amount) {
    requireAccrued(e);
    uint256 reserves0 = totalReserves();
    addReserves(e, amount);
    satisfy reserves0 > 0 && totalReserves() > reserves0;
}

/* ---------- debt rounding ---------- */

/// Repaying the maximum clears the borrower's debt exactly, leaving no dust (standard token)
rule repayMaxClearsDebt(env e, address borrower, bool behalf) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (behalf) {
        repayBorrowBehalf(e, borrower, max_uint256);
    } else {
        require borrower == e.msg.sender;
        repayBorrow(e, max_uint256);
    }
    assert borrowPrincipalOf(borrower) == 0 && borrowBalanceStored(borrower) == 0;
}

rule repayMaxClearsDebtSatisfy(env e, address borrower, bool behalf) {
    requireOutsideCaller(e);
    requireAccrued(e);
    uint256 debt0 = borrowBalanceStored(borrower);
    if (behalf) {
        repayBorrowBehalf(e, borrower, max_uint256);
    } else {
        require borrower == e.msg.sender;
        repayBorrow(e, max_uint256);
    }
    satisfy debt0 > 0;
}

/* ---------- exchange rate ---------- */

definition isMint(method f) returns bool =
    f.selector == sig:mint(uint256).selector || f.selector == sig:mintBehalf(address, uint256).selector;

/// While vTokens exist, the vToken price never falls. `syncCash` is the one admin exception: it sets the tracked
/// cash to the real balance. A mint is `accrueInterest` (checked here) followed by a fresh mint, which the two rules
/// below check on their own.
rule exchangeRateNeverFalls(env e, method f, calldataarg args) filtered {
    f -> !f.isView && f.contract == currentContract && f.selector != sig:syncCash().selector && !isMint(f)
} {
    requireInvariant totalSupplyIsSumOfBalances();
    requireInvariant cashCoversReserves();
    requireInvariant reserveFactorAtMostOne();
    require totalSupply() > 0;
    mathint rate0 = rateOf();
    f(e, args);
    assert totalSupply() > 0 => rateOf() >= rate0;
}

rule exchangeRateNeverFallsSatisfy(env e) {
    requireInvariant cashCoversReserves();
    require totalSupply() > 0;
    mathint rate0 = rateOf();
    accrueInterest(e);
    satisfy rateOf() > rate0;
}

/// A mint in an already accrued block never lowers the vToken price: the new vTokens are rounded down
rule exchangeRateNeverFallsOnMint(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    requireInvariant totalSupplyIsSumOfBalances();
    requireInvariant cashCoversReserves();
    require totalSupply() > 0;
    mathint rate0 = rateOf();
    mint(e, amount);
    assert rateOf() >= rate0;
}

rule exchangeRateNeverFallsOnMintBehalf(env e, address receiver, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    requireInvariant totalSupplyIsSumOfBalances();
    requireInvariant cashCoversReserves();
    require totalSupply() > 0;
    mathint rate0 = rateOf();
    mintBehalf(e, receiver, amount);
    assert rateOf() >= rate0;
}

rule exchangeRateRisesOnMintSatisfy(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    require totalSupply() > 0;
    mathint rate0 = rateOf();
    mint(e, amount);
    satisfy rateOf() > rate0;
}

rule exchangeRateRisesOnMintBehalfSatisfy(env e, address receiver, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    require totalSupply() > 0;
    mathint rate0 = rateOf();
    mintBehalf(e, receiver, amount);
    satisfy rateOf() > rate0;
}

/// `redeemUnderlying` and `redeemUnderlyingBehalf` burn exactly ceil(amount * 1e18 / rate) vTokens from the redeemer
/// and pay out the burned vTokens at the stored rate, rounded down, never less than the amount asked; no other
/// account's vTokens or debt change
rule redeemUnderlyingRoundsUp(env e, address redeemer, uint256 amount, bool behalf, address other) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (!behalf) {
        require redeemer == e.msg.sender;
    }
    require other != redeemer;
    uint256 rate = exchangeRateStored();
    mathint tokens0 = accountTokensOf(redeemer);
    mathint cash0 = internalCash();
    uint256 otherTokens0 = accountTokensOf(other);
    uint256 otherPrincipal0 = borrowPrincipalOf(other);
    if (behalf) {
        redeemUnderlyingBehalf(e, redeemer, amount);
    } else {
        redeemUnderlying(e, amount);
    }
    mathint burned = tokens0 - accountTokensOf(redeemer);
    mathint paid = cash0 - internalCash();
    // Ceiling: the floor quotient, plus one when the division leaves a remainder
    mathint floorTokens = amount * 10^18 / rate;
    mathint ceilTokens = floorTokens * rate == amount * 10^18 ? floorTokens : floorTokens + 1;
    assert burned == ceilTokens;
    assert paid == rate * burned / 10^18;
    assert paid >= to_mathint(amount);
    assert accountTokensOf(other) == otherTokens0 && borrowPrincipalOf(other) == otherPrincipal0;
}

rule redeemUnderlyingRoundsUpSatisfy(env e, address redeemer, uint256 amount, bool behalf) {
    requireOutsideCaller(e);
    requireAccrued(e);
    if (!behalf) {
        require redeemer == e.msg.sender;
    }
    uint256 cash0 = internalCash();
    if (behalf) {
        redeemUnderlyingBehalf(e, redeemer, amount);
    } else {
        redeemUnderlying(e, amount);
    }
    satisfy to_mathint(cash0 - internalCash()) > to_mathint(amount) && (behalf => redeemer != e.msg.sender);
}

/// A mint that gives the minter no vTokens takes less than the price of one vToken unit: the minted vTokens are
/// the amount taken at the stored rate, rounded down, with no minimum
rule zeroTokenMintTakesLessThanOneVToken(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    uint256 rate = exchangeRateStored();
    uint256 tokens0 = accountTokensOf(e.msg.sender);
    uint256 cash0 = internalCash();
    mint(e, amount);
    mathint taken = internalCash() - cash0;
    assert accountTokensOf(e.msg.sender) == tokens0 => taken * 10^18 < to_mathint(rate);
}

rule zeroTokenMintTakesLessThanOneVTokenSatisfy(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    uint256 tokens0 = accountTokensOf(e.msg.sender);
    uint256 cash0 = internalCash();
    mint(e, amount);
    satisfy accountTokensOf(e.msg.sender) == tokens0 && internalCash() > cash0;
}

/* ---------- round trips ---------- */

/// Minting and then redeeming the minted vTokens never returns more underlying than was put in
rule mintThenRedeemNoProfit(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    requireInvariant totalSupplyIsSumOfBalances();
    requireInvariant cashCoversReserves();
    // With no vTokens out, the first minter also takes any cash left in the market. `addMarket` mints an initial
    // supply to stop that, so this rule checks the round trip on a market that has vTokens.
    require totalSupply() > 0;
    address s = e.msg.sender;
    uint256 bal0 = underlyingBalanceOf(s);
    uint256 tokens0 = accountTokensOf(s);
    mint(e, amount);
    uint256 minted = assert_uint256(accountTokensOf(s) - tokens0);
    redeem(e, minted);
    assert underlyingBalanceOf(s) <= bal0;
}

rule mintThenRedeemNoProfitSatisfy(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    require totalSupply() > 0;
    address s = e.msg.sender;
    uint256 tokens0 = accountTokensOf(s);
    mint(e, amount);
    uint256 minted = assert_uint256(accountTokensOf(s) - tokens0);
    redeem(e, minted);
    satisfy minted > 0;
}

/// Borrowing and repaying in the same block makes no profit: repaying the maximum after a borrow pays back the
/// borrowed amount plus any earlier debt, exactly
rule borrowRepaySameBlockNoProfit(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    address s = e.msg.sender;
    uint256 debt0 = borrowBalanceStored(s);
    uint256 bal0 = underlyingBalanceOf(s);
    uint256 cash0 = internalCash();
    borrow(e, amount);
    repayBorrow(e, max_uint256);
    assert borrowBalanceStored(s) == 0;
    assert to_mathint(underlyingBalanceOf(s)) == bal0 - debt0;
    assert to_mathint(internalCash()) == cash0 + debt0;
}

rule borrowRepaySameBlockNoProfitSatisfy(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    borrow(e, amount);
    repayBorrow(e, max_uint256);
    satisfy amount > 0;
}

/* ---------- vToken transfers ---------- */

/// `transferFrom` lowers the allowance by exactly the amount moved, unless the spender is the owner or the
/// allowance is unlimited
rule transferFromSpendsAllowanceExactly(env e, address src, address dst, uint256 amount) {
    address spender = e.msg.sender;
    uint256 allow0 = allowance(src, spender);
    transferFrom(e, src, dst, amount);
    assert spender != src && allow0 != max_uint256 => to_mathint(allowance(src, spender)) == allow0 - amount;
    assert spender == src || allow0 == max_uint256 => allowance(src, spender) == allow0;
}

rule transferFromSpendsAllowanceExactlySatisfy(env e, address src, address dst, uint256 amount) {
    uint256 allow0 = allowance(src, e.msg.sender);
    transferFrom(e, src, dst, amount);
    satisfy e.msg.sender != src && allow0 != max_uint256 && amount > 0;
}

/// A transfer to oneself is refused, through either entry point
rule selfTransferRefused(env e, address src, uint256 amount, bool viaFrom) {
    if (viaFrom) {
        transferFrom@withrevert(e, src, src, amount);
    } else {
        transfer@withrevert(e, e.msg.sender, amount);
    }
    assert lastReverted;
}

rule transferSatisfy(env e, address dst, uint256 amount) {
    transfer(e, dst, amount);
    satisfy amount > 0;
}

/* ---------- seize split ---------- */

/// `seize` takes `seizeTokens` from the borrower. The protocol cut is
/// floor(floor(seizeTokens * share / 1e18) * 1e18 / incentive) vTokens (VToken.sol:1294-1295) and leaves the supply;
/// the liquidator gets the rest. No other account's vTokens change.
rule seizeSplitExact(env e, address liquidator, address borrower, uint256 seizeTokens, address other) {
    require other != liquidator && other != borrower;
    uint256 share = protocolSeizeShareMantissa();
    uint256 incentive = incentiveG[currentContract];
    mathint supply0 = totalSupply();
    mathint borrowerTokens0 = accountTokensOf(borrower);
    mathint liquidatorTokens0 = accountTokensOf(liquidator);
    uint256 otherTokens0 = accountTokensOf(other);
    seize(e, liquidator, borrower, seizeTokens);
    mathint protocolTokens = (seizeTokens * share / 10^18) * 10^18 / incentive;
    assert borrowerTokens0 - accountTokensOf(borrower) == to_mathint(seizeTokens);
    assert accountTokensOf(liquidator) - liquidatorTokens0 == seizeTokens - protocolTokens;
    assert supply0 - totalSupply() == protocolTokens;
    assert accountTokensOf(other) == otherTokens0;
}

rule seizeSplitExactSatisfy(env e, address liquidator, address borrower, uint256 seizeTokens) {
    mathint supply0 = totalSupply();
    seize(e, liquidator, borrower, seizeTokens);
    satisfy supply0 - totalSupply() > 0;
}

/* ---------- Comptroller hook arguments ---------- */

/*
 * Each entry point calls its `pre*Hook` with this market, the right accounts and the real amount. The rules are
 * parametric over the entry points of one hook, so each entry point is checked, and reached, on its own.
 * Each starts with no recorded call: `hookCalledG` is spec bookkeeping, so clearing it assumes nothing about the
 * market, and the checks then see this call's hook.
 */

/// `mint` and `mintBehalf` pass the minter and the amount asked
rule preMintHookGetsCallArgs(env e, method f, address minter, uint256 amount) filtered {
    f -> f.selector == sig:mint(uint256).selector || f.selector == sig:mintBehalf(address, uint256).selector
} {
    require !hookCalledG[0];
    if (f.selector == sig:mint(uint256).selector) {
        require minter == e.msg.sender;
        mint(e, amount);
    } else {
        mintBehalf(e, minter, amount);
    }
    assert hookCalledG[0] && hookMarketG[0] == currentContract;
    assert hookArg1G[0] == minter && hookAmountG[0] == amount;
}

rule preMintHookGetsCallArgsSatisfy(env e, method f, address minter, uint256 amount) filtered {
    f -> f.selector == sig:mint(uint256).selector || f.selector == sig:mintBehalf(address, uint256).selector
} {
    if (f.selector == sig:mint(uint256).selector) {
        require minter == e.msg.sender;
        mint(e, amount);
    } else {
        mintBehalf(e, minter, amount);
    }
    satisfy amount > 0;
}

definition isRedeem(method f) returns bool =
    f.selector == sig:redeem(uint256).selector ||
    f.selector == sig:redeemBehalf(address, uint256).selector ||
    f.selector == sig:redeemUnderlying(uint256).selector ||
    f.selector == sig:redeemUnderlyingBehalf(address, uint256).selector;

/// The four redeem forms pass the redeemer and the vTokens actually burned: the input for `redeem` and
/// `redeemBehalf`, the rounded-up vTokens for the underlying forms
rule preRedeemHookGetsCallArgs(env e, method f, address redeemer, uint256 amount) filtered { f -> isRedeem(f) } {
    require !hookCalledG[1];
    mathint tokens0 = accountTokensOf(redeemer);
    if (f.selector == sig:redeem(uint256).selector) {
        require redeemer == e.msg.sender;
        redeem(e, amount);
    } else if (f.selector == sig:redeemBehalf(address, uint256).selector) {
        redeemBehalf(e, redeemer, amount);
    } else if (f.selector == sig:redeemUnderlying(uint256).selector) {
        require redeemer == e.msg.sender;
        redeemUnderlying(e, amount);
    } else {
        redeemUnderlyingBehalf(e, redeemer, amount);
    }
    bool byTokens = f.selector == sig:redeem(uint256).selector ||
        f.selector == sig:redeemBehalf(address, uint256).selector;
    assert hookCalledG[1] && hookMarketG[1] == currentContract && hookArg1G[1] == redeemer;
    assert to_mathint(hookAmountG[1]) == tokens0 - accountTokensOf(redeemer);
    assert byTokens => hookAmountG[1] == amount;
}

rule preRedeemHookGetsCallArgsSatisfy(env e, method f, address redeemer, uint256 amount) filtered {
    f -> isRedeem(f)
} {
    if (f.selector == sig:redeem(uint256).selector) {
        require redeemer == e.msg.sender;
        redeem(e, amount);
    } else if (f.selector == sig:redeemBehalf(address, uint256).selector) {
        redeemBehalf(e, redeemer, amount);
    } else if (f.selector == sig:redeemUnderlying(uint256).selector) {
        require redeemer == e.msg.sender;
        redeemUnderlying(e, amount);
    } else {
        redeemUnderlyingBehalf(e, redeemer, amount);
    }
    satisfy hookAmountG[1] > 0;
}

/// `borrow` and `borrowBehalf` pass the borrower and the amount asked
rule preBorrowHookGetsCallArgs(env e, method f, address borrower, uint256 amount) filtered {
    f -> f.selector == sig:borrow(uint256).selector || f.selector == sig:borrowBehalf(address, uint256).selector
} {
    require !hookCalledG[2];
    if (f.selector == sig:borrow(uint256).selector) {
        require borrower == e.msg.sender;
        borrow(e, amount);
    } else {
        borrowBehalf(e, borrower, amount);
    }
    assert hookCalledG[2] && hookMarketG[2] == currentContract;
    assert hookArg1G[2] == borrower && hookAmountG[2] == amount;
}

rule preBorrowHookGetsCallArgsSatisfy(env e, method f, address borrower, uint256 amount) filtered {
    f -> f.selector == sig:borrow(uint256).selector || f.selector == sig:borrowBehalf(address, uint256).selector
} {
    if (f.selector == sig:borrow(uint256).selector) {
        require borrower == e.msg.sender;
        borrow(e, amount);
    } else {
        borrowBehalf(e, borrower, amount);
    }
    satisfy amount > 0;
}

/// `repayBorrow` and `repayBorrowBehalf` pass the borrower (the hook takes no amount)
rule preRepayHookGetsCallArgs(env e, method f, address borrower, uint256 amount) filtered {
    f -> f.selector == sig:repayBorrow(uint256).selector ||
         f.selector == sig:repayBorrowBehalf(address, uint256).selector
} {
    require !hookCalledG[3];
    if (f.selector == sig:repayBorrow(uint256).selector) {
        require borrower == e.msg.sender;
        repayBorrow(e, amount);
    } else {
        repayBorrowBehalf(e, borrower, amount);
    }
    assert hookCalledG[3] && hookMarketG[3] == currentContract && hookArg1G[3] == borrower;
}

rule preRepayHookGetsCallArgsSatisfy(env e, method f, address borrower, uint256 amount) filtered {
    f -> f.selector == sig:repayBorrow(uint256).selector ||
         f.selector == sig:repayBorrowBehalf(address, uint256).selector
} {
    if (f.selector == sig:repayBorrow(uint256).selector) {
        require borrower == e.msg.sender;
        repayBorrow(e, amount);
    } else {
        repayBorrowBehalf(e, borrower, amount);
    }
    satisfy borrower != e.msg.sender || amount > 0;
}

/// `liquidateBorrow` and `forceLiquidateBorrow` pass the collateral market, the borrower, the repay amount asked and
/// the skip flag (always false for `liquidateBorrow`)
rule preLiquidateHookGetsCallArgs(
    env e, method f, address liquidator, address borrower, uint256 amount, address collateral, bool skip
) filtered {
    f -> f.selector == sig:liquidateBorrow(address, uint256, address).selector ||
         f.selector == sig:forceLiquidateBorrow(address, address, uint256, address, bool).selector
} {
    require !hookCalledG[4];
    if (f.selector == sig:liquidateBorrow(address, uint256, address).selector) {
        require !skip;
        liquidateBorrow(e, borrower, amount, collateral);
    } else {
        forceLiquidateBorrow(e, liquidator, borrower, amount, collateral, skip);
    }
    assert hookCalledG[4] && hookMarketG[4] == currentContract;
    assert hookArg1G[4] == collateral && hookArg2G[4] == borrower;
    assert hookAmountG[4] == amount && hookFlagG[4] == skip;
}

rule preLiquidateHookGetsCallArgsSatisfy(
    env e, method f, address liquidator, address borrower, uint256 amount, address collateral, bool skip
) filtered {
    f -> f.selector == sig:liquidateBorrow(address, uint256, address).selector ||
         f.selector == sig:forceLiquidateBorrow(address, address, uint256, address, bool).selector
} {
    if (f.selector == sig:liquidateBorrow(address, uint256, address).selector) {
        liquidateBorrow(e, borrower, amount, collateral);
    } else {
        forceLiquidateBorrow(e, liquidator, borrower, amount, collateral, skip);
    }
    satisfy collateral != currentContract;
}

/// `seize` passes the caller as the seizer market, then the liquidator and the borrower
rule preSeizeHookGetsCallArgs(env e, address liquidator, address borrower, uint256 seizeTokens) {
    require !hookCalledG[5];
    seize(e, liquidator, borrower, seizeTokens);
    assert hookCalledG[5] && hookMarketG[5] == currentContract && hookArg1G[5] == e.msg.sender;
    assert hookArg2G[5] == liquidator && hookArg3G[5] == borrower;
}

rule preSeizeHookGetsCallArgsSatisfy(env e, address liquidator, address borrower, uint256 seizeTokens) {
    seize(e, liquidator, borrower, seizeTokens);
    satisfy seizeTokens > 0 && e.msg.sender != currentContract;
}

/// `transfer` and `transferFrom` pass the source, the destination and the vTokens moved
rule preTransferHookGetsCallArgs(env e, method f, address src, address dst, uint256 amount) filtered {
    f -> f.selector == sig:transfer(address, uint256).selector ||
         f.selector == sig:transferFrom(address, address, uint256).selector
} {
    require !hookCalledG[6];
    if (f.selector == sig:transfer(address, uint256).selector) {
        require src == e.msg.sender;
        transfer(e, dst, amount);
    } else {
        transferFrom(e, src, dst, amount);
    }
    assert hookCalledG[6] && hookMarketG[6] == currentContract;
    assert hookArg1G[6] == src && hookArg2G[6] == dst && hookAmountG[6] == amount;
}

rule preTransferHookGetsCallArgsSatisfy(env e, method f, address src, address dst, uint256 amount) filtered {
    f -> f.selector == sig:transfer(address, uint256).selector ||
         f.selector == sig:transferFrom(address, address, uint256).selector
} {
    if (f.selector == sig:transfer(address, uint256).selector) {
        require src == e.msg.sender;
        transfer(e, dst, amount);
    } else {
        transferFrom(e, src, dst, amount);
    }
    satisfy amount > 0;
}
