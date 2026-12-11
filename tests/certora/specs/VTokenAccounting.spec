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

/// `redeemUnderlying` rounds the burned vTokens up: the payout is the burned vTokens at the stored rate, rounded
/// down, and never less than the amount asked
rule redeemUnderlyingRoundsUp(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    uint256 rate = exchangeRateStored();
    uint256 tokens0 = accountTokensOf(e.msg.sender);
    uint256 cash0 = internalCash();
    redeemUnderlying(e, amount);
    mathint burned = tokens0 - accountTokensOf(e.msg.sender);
    mathint paid = cash0 - internalCash();
    assert paid == rate * burned / 10^18;
    assert paid >= to_mathint(amount);
}

rule redeemUnderlyingRoundsUpSatisfy(env e, uint256 amount) {
    requireOutsideCaller(e);
    requireAccrued(e);
    uint256 rate = exchangeRateStored();
    uint256 cash0 = internalCash();
    redeemUnderlying(e, amount);
    satisfy to_mathint(cash0 - internalCash()) > to_mathint(amount);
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
