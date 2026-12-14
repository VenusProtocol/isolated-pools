import "VTokenSetup.spec";

/*
 * Helpers shared by the market specs. Nothing here adds an assumption of its own; each `require` names what backs it.
 */

/// The market never calls one of its own state-changing functions or a token function as `msg.sender`; its only
/// self-call is `exchangeRateCurrent` from `balanceOfUnderlying`, an internal jump.
function requireOutsideCaller(env e) {
    require e.msg.sender != currentContract;
}

/// The exchange rate as `_exchangeRateStored` computes it (VToken.sol:1664), in mathint so reading it never reverts:
/// (cash + borrows + bad debt - reserves) * 1e18 / supply, or the initial rate while no vTokens exist.
function rateOf() returns mathint {
    if (totalSupply() == 0) {
        return to_mathint(initialExchangeRate());
    }
    mathint value = internalCash() + totalBorrows() + badDebt() - totalReserves();
    return value * 10^18 / totalSupply();
}

/// The market's value that backs vTokens: cash + borrows + bad debt - reserves
function backingOf() returns mathint {
    return internalCash() + totalBorrows() + badDebt() - totalReserves();
}

/// Borrow balance as `_borrowBalanceStored` computes it (VToken.sol:1640), in mathint
function debtOf(address a) returns mathint {
    if (borrowPrincipalOf(a) == 0) {
        return 0;
    }
    return borrowPrincipalOf(a) * borrowIndex() / borrowInterestIndexOf(a);
}

/// Functions that start with `accrueInterest`
definition accruesFirst(method f) returns bool =
    f.selector == sig:mint(uint256).selector ||
    f.selector == sig:mintBehalf(address, uint256).selector ||
    f.selector == sig:redeem(uint256).selector ||
    f.selector == sig:redeemBehalf(address, uint256).selector ||
    f.selector == sig:redeemUnderlying(uint256).selector ||
    f.selector == sig:redeemUnderlyingBehalf(address, uint256).selector ||
    f.selector == sig:borrow(uint256).selector ||
    f.selector == sig:borrowBehalf(address, uint256).selector ||
    f.selector == sig:repayBorrow(uint256).selector ||
    f.selector == sig:repayBorrowBehalf(address, uint256).selector ||
    f.selector == sig:liquidateBorrow(address, uint256, address).selector ||
    f.selector == sig:forceLiquidateBorrow(address, address, uint256, address, bool).selector ||
    f.selector == sig:setReserveFactor(uint256).selector ||
    f.selector == sig:reduceReserves(uint256).selector ||
    f.selector == sig:addReserves(uint256).selector ||
    f.selector == sig:setInterestRateModel(address).selector ||
    f.selector == sig:totalBorrowsCurrent().selector ||
    f.selector == sig:borrowBalanceCurrent(address).selector ||
    f.selector == sig:exchangeRateCurrent().selector ||
    f.selector == sig:balanceOfUnderlying(address).selector ||
    f.selector == sig:accrueInterest().selector;

/// `initialize`, the market's only initializer (it has no reinitializer)
definition isInitialize(method f) returns bool =
    f.selector == sig:initialize(
        address, address, address, uint256, string, string, uint8, address, address,
        VTokenInterface.RiskManagementInit, uint256
    ).selector;
