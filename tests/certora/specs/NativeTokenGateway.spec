/*
 * NativeTokenGateway: keeps no user money, acts only for the caller, mints for the named minter, access control.
 *
 * - Wrapped native token: the repo's `WrappedNative` (contracts/test), linked as `wNativeToken`.
 * - Market (`vWNativeToken`): each call applies what `VToken.sol` does for the gateway, with the wrapped token moved
 *   by the real token code. `mintBehalf` pulls exactly `amount` from the gateway; `redeemBehalf` sends
 *   tokens x exchange rate / 1e18 to the gateway; `redeemUnderlyingBehalf` sends any `paid >= amount`, since the
 *   market burns vTokens rounded up and pays for every token burned; `borrowBehalf` sends
 *   exactly `amount` to the gateway if the borrower approved it as delegate; `repayBorrowBehalf` pulls
 *   min(amount, debt) and lowers the debt. Each may also revert, read from `vTokenRevertsG` (pauses, liquidity,
 *   caps: the VToken and Comptroller specs cover those). The account each call acts for is recorded.
 * - Native transfers to a caller: `optimistic_fallback` (conf) assumes the receiver's fallback changes no state here.
 */

using WrappedNative as wnative;

methods {
    function wNativeToken() external returns (address) envfree;
    function vWNativeToken() external returns (address) envfree;
    function owner() external returns (address) envfree;
    function pendingOwner() external returns (address) envfree;
    function wnative.balanceOf(address) external returns (uint256) envfree;
    function wnative.allowance(address, address) external returns (uint256) envfree;

    function _.mintBehalf(address minter, uint256 amount) external =>
        mintBehalfCVL(calledContract, minter, amount) expect uint256;
    function _.redeemBehalf(address redeemer, uint256 tokens) external =>
        redeemCVL(calledContract, redeemer, require_uint256((tokens * vRateG) / 10^18)) expect uint256;
    function _.redeemUnderlyingBehalf(address redeemer, uint256 amount) external =>
        redeemUnderlyingCVL(calledContract, redeemer, amount) expect uint256;
    function _.borrowBehalf(address borrower, uint256 amount) external =>
        borrowBehalfCVL(calledContract, borrower, amount) expect uint256;
    function _.repayBorrowBehalf(address borrower, uint256 amount) external =>
        repayBehalfCVL(calledContract, borrower, amount) expect uint256;
    function _.borrowBalanceCurrent(address account) external => vDebtG[account] expect uint256;
}

persistent ghost bool vTokenRevertsG;
persistent ghost uint256 vRateG;
persistent ghost mapping(address => bool) delegateApprovedG;
ghost mapping(address => uint256) vDebtG;

/// The last account a market call acted for, whether one happened, and the amount minted per minter in this call
ghost address actedForG;
ghost bool marketCalledG;
ghost mapping(address => mathint) mintedForG;

/// The amount the last redeem paid the gateway
ghost uint256 redeemPaidG;

function marketEnv(env eV, address vToken) {
    require eV.msg.sender == vToken;
    require eV.msg.value == 0;
}

function actFor(address account) {
    if (vTokenRevertsG) {
        revert("market call failed");
    }
    actedForG = account;
    marketCalledG = true;
}

function mintBehalfCVL(address vToken, address minter, uint256 amount) returns uint256 {
    actFor(minter);
    env eV;
    marketEnv(eV, vToken);
    require wnative.transferFrom(eV, currentContract, vToken, amount);
    mintedForG[minter] = mintedForG[minter] + amount;
    return 0;
}

function redeemCVL(address vToken, address redeemer, uint256 amount) returns uint256 {
    actFor(redeemer);
    env eV;
    marketEnv(eV, vToken);
    require wnative.transfer(eV, currentContract, amount);
    redeemPaidG = amount;
    return 0;
}

/// Bound: the market burns ceil(amount x 1e18 / rate) vTokens and pays rate x burned / 1e18, which is at least
/// `amount`
function redeemUnderlyingCVL(address vToken, address redeemer, uint256 amount) returns uint256 {
    uint256 paid;
    require paid >= amount;
    return redeemCVL(vToken, redeemer, paid);
}

function borrowBehalfCVL(address vToken, address borrower, uint256 amount) returns uint256 {
    actFor(borrower);
    if (!delegateApprovedG[borrower]) {
        revert("delegate not approved");
    }
    env eV;
    marketEnv(eV, vToken);
    require wnative.transfer(eV, currentContract, amount);
    vDebtG[borrower] = require_uint256(vDebtG[borrower] + amount);
    return 0;
}

function repayBehalfCVL(address vToken, address borrower, uint256 amount) returns uint256 {
    actFor(borrower);
    uint256 actual = amount >= vDebtG[borrower] ? vDebtG[borrower] : amount;
    env eV;
    marketEnv(eV, vToken);
    require wnative.transferFrom(eV, currentContract, vToken, actual);
    vDebtG[borrower] = assert_uint256(vDebtG[borrower] - actual);
    return 0;
}

/// Bound: the linked wrapped token is the one the constructor read; the caller is a user, not the gateway, the
/// wrapped token or the market (none of them calls the gateway)
function gatewaySetup(env e) {
    address vToken = vWNativeToken();
    require wNativeToken() == wnative;
    require vToken != wnative && vToken != currentContract;
    require e.msg.sender != currentContract && e.msg.sender != wnative && e.msg.sender != vToken;
    require !marketCalledG;
}

definition isUserCall(method f) returns bool =
    f.selector == sig:wrapAndSupply(address).selector ||
    f.selector == sig:redeemUnderlyingAndUnwrap(uint256).selector ||
    f.selector == sig:redeemAndUnwrap(uint256).selector ||
    f.selector == sig:borrowAndUnwrap(uint256).selector ||
    f.selector == sig:wrapAndRepay().selector;

definition setsApproval(method f) returns bool =
    f.selector == sig:wrapAndSupply(address).selector || f.selector == sig:wrapAndRepay().selector;

// ---------------------------------------------------------------- no user money left behind

/// After any user call the gateway holds exactly the native and wrapped balance it started with, and leaves the
/// market no allowance
rule gatewayKeepsNoUserMoney(env e, method f, calldataarg args) filtered { f -> isUserCall(f) } {
    gatewaySetup(e);
    uint256 native0 = nativeBalances[currentContract];
    uint256 wrapped0 = wnative.balanceOf(currentContract);
    uint256 allowance0 = wnative.allowance(currentContract, vWNativeToken());
    f(e, args);
    assert nativeBalances[currentContract] == native0;
    assert wnative.balanceOf(currentContract) == wrapped0;
    assert wnative.allowance(currentContract, vWNativeToken()) == (setsApproval(f) ? 0 : allowance0);
}

rule gatewayUserCallsSatisfy(env e, method f, calldataarg args) filtered { f -> isUserCall(f) } {
    gatewaySetup(e);
    f(e, args);
    satisfy marketCalledG;
}

/// Repaying more than the debt sends the excess back to the caller
rule repayDustSatisfy(env e) {
    gatewaySetup(e);
    require to_mathint(e.msg.value) > to_mathint(vDebtG[e.msg.sender]);
    wrapAndRepay(e);
    satisfy vDebtG[e.msg.sender] == 0;
}

// ---------------------------------------------------------------- acts only for the caller

/// Borrow, redeem and repay act only for the caller; only the mint path may name someone else
rule gatewayActsOnlyForCaller(env e, method f, calldataarg args) filtered { f -> isUserCall(f) } {
    gatewaySetup(e);
    f(e, args);
    assert (marketCalledG && f.selector != sig:wrapAndSupply(address).selector) => actedForG == e.msg.sender;
}

/// A borrow sends the caller exactly the amount borrowed, in native token
rule borrowPaysCaller(env e, uint256 amount) {
    gatewaySetup(e);
    mathint native0 = nativeBalances[e.msg.sender];
    borrowAndUnwrap(e, amount);
    assert actedForG == e.msg.sender;
    assert nativeBalances[e.msg.sender] - native0 == to_mathint(amount);
}

rule borrowPaysCallerSatisfy(env e, uint256 amount) {
    gatewaySetup(e);
    borrowAndUnwrap(e, amount);
    satisfy amount > 0;
}

/// A redeem (either form) sends the caller exactly what the market paid out, in native token: the paid amount for
/// `redeemUnderlyingAndUnwrap`, which may exceed the input, and tokens x rate / 1e18 for `redeemAndUnwrap`
rule redeemPaysCaller(env e, bool underlying, uint256 amount) {
    gatewaySetup(e);
    mathint native0 = nativeBalances[e.msg.sender];
    if (underlying) {
        redeemUnderlyingAndUnwrap(e, amount);
    } else {
        redeemAndUnwrap(e, amount);
    }
    assert actedForG == e.msg.sender;
    assert nativeBalances[e.msg.sender] - native0 ==
        (underlying ? to_mathint(redeemPaidG) : (amount * vRateG) / 10^18);
}

/// Reachability of the underlying form when the market pays more than the input
rule redeemUnderlyingSatisfy(env e, uint256 amount) {
    gatewaySetup(e);
    mathint native0 = nativeBalances[e.msg.sender];
    redeemUnderlyingAndUnwrap(e, amount);
    satisfy redeemPaidG > amount && nativeBalances[e.msg.sender] - native0 == to_mathint(redeemPaidG);
}

/// Reachability of the token form with a nonzero payout
rule redeemTokensSatisfy(env e, uint256 tokens) {
    gatewaySetup(e);
    redeemAndUnwrap(e, tokens);
    satisfy actedForG == e.msg.sender && redeemPaidG > 0;
}

// ---------------------------------------------------------------- mint path

/// The mint path wraps the sent value and mints exactly that much for the named minter through `mintBehalf`
rule wrapAndSupplyMintsForMinter(env e, address minter) {
    gatewaySetup(e);
    require mintedForG[minter] == 0;
    wrapAndSupply(e, minter);
    assert actedForG == minter;
    assert mintedForG[minter] == to_mathint(e.msg.value);
}

rule wrapAndSupplySatisfy(env e, address minter) {
    gatewaySetup(e);
    require minter != e.msg.sender;
    wrapAndSupply(e, minter);
    satisfy actedForG == minter;
}

// ---------------------------------------------------------------- access control

definition isOwnerOnly(method f) returns bool =
    f.selector == sig:sweepNative().selector ||
    f.selector == sig:sweepToken(address).selector ||
    f.selector == sig:transferOwnership(address).selector ||
    f.selector == sig:renounceOwnership().selector;

rule ownerOnlyRejectsWrongCaller(env e, method f, calldataarg args) filtered { f -> isOwnerOnly(f) } {
    require e.msg.sender != owner();
    f@withrevert(e, args);
    assert lastReverted;
}

rule ownerOnlySatisfy(env e, method f, calldataarg args) filtered { f -> isOwnerOnly(f) } {
    require e.msg.sender == owner();
    f(e, args);
    satisfy true;
}

rule acceptOwnershipOnlyPendingOwner(env e) {
    address pending0 = pendingOwner();
    acceptOwnership(e);
    assert e.msg.sender == pending0 && owner() == pending0;
}

rule acceptOwnershipSatisfy(env e) {
    acceptOwnership(e);
    satisfy true;
}
