import "VTokenCommon.spec";

/*
 * The market with the real ProtocolShareReserve linked: interest updates and seizes never fail because the reserve
 * rejects the pool.
 *
 * The reserve rejects a call (`updateAssetsState`, ProtocolShareReserve.sol:322-333) only when the caller's
 * Comptroller says it is not a Comptroller, the asset is 0, the reserve is already inside a guarded call, or the
 * pool registry has no market for the asset in that pool. For a listed market none of these hold: the Comptroller
 * marker is true, the underlying is set, and the registry maps (pool, underlying) to the market. The rules below
 * assume exactly that listed state, then prove the market's calls into the reserve go through.
 *
 * Pool registry `getVTokenForAsset`: answers from `registryG`, any value.
 */

using ERC20Standard as token;
using ProtocolShareReserve as psr;

methods {
    function token.balanceOf(address) external returns (uint256) envfree;
    function psr.totalAssetReserve(address) external returns (uint256) envfree;
    function psr.assetsReserves(address, address, ProtocolShareReserve.Schema) external returns (uint256) envfree;
    function psr.CORE_POOL_COMPTROLLER() external returns (address) envfree;

    function _.getVTokenForAsset(address pool, address asset) external => registryG[pool][asset] expect address;
    // The reserve reads `asset.balanceOf` with the asset passed as an argument, so the Prover did not resolve it
    // and returned no data (a revert). The asset is the linked underlying.
    function _.balanceOf(address) external => DISPATCHER(true);
}

persistent ghost mapping(address => mapping(address => address)) registryG;

definition BOUND() returns mathint = 2^128;

/// The market is listed in its pool as the reserve sees it, and the reserve is not inside a guarded call
function requireListedInReserve() {
    address pool = comptroller();
    address asset = underlying();
    require isComptrollerG;
    require asset != 0;
    require registryG[pool][asset] == currentContract;
    // ReentrancyGuard: 2 is "entered". The reserve never calls a market back (ProtocolShareReserve.sol:322-349),
    // so no market call reaches it while it runs.
    require psr._status != 2;
}

/// The reserve's own totals stay below 2^128, so adding one transfer cannot overflow them
function requireReserveTotalsBounded() {
    address pool = comptroller();
    address asset = underlying();
    require to_mathint(psr.totalAssetReserve(asset)) < BOUND();
    require to_mathint(psr.assetsReserves(pool, asset, ProtocolShareReserve.Schema.PROTOCOL_RESERVES)) < BOUND();
    require to_mathint(psr.assetsReserves(pool, asset, ProtocolShareReserve.Schema.ADDITIONAL_REVENUE)) < BOUND();
    require to_mathint(token.balanceOf(psr)) < BOUND();
}

/// The reserve accepts the update for a listed market, for both income types
rule reserveAcceptsListedPool(env e, IProtocolShareReserve.IncomeType incomeType) {
    require e.msg.value == 0;
    requireListedInReserve();
    requireReserveTotalsBounded();
    address pool = comptroller();
    psr.updateAssetsState@withrevert(e, pool, underlying(), incomeType);
    assert !lastReverted;
}

/// What a rejection looks like: an asset the registry does not map in a non-core pool reverts
rule reserveRejectsUnlistedPool(env e, address pool, address asset, IProtocolShareReserve.IncomeType incomeType) {
    require registryG[pool][asset] == 0 && pool != psr.CORE_POOL_COMPTROLLER();
    psr.updateAssetsState@withrevert(e, pool, asset, incomeType);
    assert lastReverted;
}

rule reserveAcceptsListedPoolSatisfy(env e, IProtocolShareReserve.IncomeType incomeType) {
    requireListedInReserve();
    address pool = comptroller();
    psr.updateAssetsState@withrevert(e, pool, underlying(), incomeType);
    satisfy !lastReverted;
}

/// Reachability: the rejection comes from the registry check, with every earlier check passing
rule reserveRejectsUnlistedPoolSatisfy(env e, address pool, address asset, IProtocolShareReserve.IncomeType incomeType) {
    require isComptrollerG && asset != 0 && psr._status != 2 && e.msg.value == 0;
    require registryG[pool][asset] == 0 && pool != psr.CORE_POOL_COMPTROLLER();
    psr.updateAssetsState@withrevert(e, pool, asset, incomeType);
    satisfy lastReverted;
}

/// An interest update that is due to send reserves to the reserve does not revert, on any market state where
/// its own math and transfer cannot fail
rule accrueInterestNotRejectedByReserve(env e) {
    require e.msg.value == 0;
    require !isTimeBased();
    requireListedInReserve();
    requireReserveTotalsBounded();
    require protocolShareReserve() == psr;
    uint256 block0 = accrualBlockNumber();
    require block0 < e.block.number && to_mathint(e.block.number) < 2^40;
    // `reduceReservesBlockNumber` is only ever set to the current block (VToken.sol:887), so never in the future
    require reduceReservesBlockNumber() <= e.block.number;
    // The model's rate is within the cap; above it is the documented `accrueRevertsOnRateCap`
    require borrowRateG(internalCash(), totalBorrows(), totalReserves(), badDebt()) <= maxBorrowRate();
    require maxBorrowRate() <= 10^18;
    // Backed by `reserveFactorAtMostOne` (VTokenAccounting.spec)
    require reserveFactorMantissa() <= 10^18;
    // Backed by `internalCashAtMostBalance` (VTokenCash.spec)
    require internalCash() <= underlyingBalance();
    require to_mathint(totalBorrows()) < 2^100 && to_mathint(totalReserves()) < 2^100;
    require to_mathint(borrowIndex()) < 2^100 && to_mathint(internalCash()) < BOUND();

    accrueInterest@withrevert(e);

    assert !lastReverted;
}

rule accrueInterestNotRejectedByReserveSatisfy(env e) {
    require !isTimeBased();
    requireListedInReserve();
    require protocolShareReserve() == psr;
    uint256 psrBal0 = token.balanceOf(psr);
    accrueInterest@withrevert(e);
    satisfy !lastReverted && token.balanceOf(psr) > psrBal0;
}

/// A seize does not revert because of the reserve: outside its own documented failures (`seizeFailsAsDocumented`)
/// and a protocol cut above the tracked cash, it succeeds with the real reserve linked
rule seizeNotRejectedByReserve(env e, address liquidator, address borrower, uint256 tokens) {
    require e.msg.value == 0;
    requireOutsideCaller(e);
    requireListedInReserve();
    requireReserveTotalsBounded();
    require protocolShareReserve() == psr && psr != currentContract;
    require notEntered() && !hookRevertsG[5] && !hookRevertsG[12];
    require liquidator != borrower && tokens <= accountTokensOf(borrower);
    // Backed by `totalSupplyIsSumOfBalances` (VTokenAccounting.spec): two balances together are at most the supply
    require accountTokensOf(borrower) + accountTokensOf(liquidator) <= to_mathint(totalSupply());
    // `setProtocolSeizeShare` keeps share + 1e18 <= incentive (VToken.sol:475)
    uint256 incentive = incentiveG[currentContract];
    uint256 share = protocolSeizeShareMantissa();
    require share + 10^18 <= to_mathint(incentive) && to_mathint(incentive) < BOUND();
    require to_mathint(tokens) < BOUND() && to_mathint(totalSupply()) < BOUND();
    // Backed by `cashCoversReserves` (VTokenAccounting.spec)
    require backingOf() >= 0 && backingOf() < BOUND();
    // Backed by `internalCashAtMostBalance` (VTokenCash.spec)
    require internalCash() <= underlyingBalance();
    // Real token totals are far below 2^128, so the exchange rate sum cannot overflow
    require internalCash() + totalBorrows() + badDebt() < BOUND();
    // The protocol cut, as `_seize` computes it (VToken.sol:1294-1298), fits in the tracked cash
    mathint protocolTokens = (tokens * share / 10^18) * 10^18 / incentive;
    mathint protocolAmount = rateOf() * protocolTokens / 10^18;
    require protocolAmount <= to_mathint(internalCash());

    seize@withrevert(e, liquidator, borrower, tokens);

    assert !lastReverted;
}

rule seizeNotRejectedByReserveSatisfy(env e, address liquidator, address borrower, uint256 tokens) {
    requireListedInReserve();
    require protocolShareReserve() == psr;
    uint256 psrBal0 = token.balanceOf(psr);
    seize@withrevert(e, liquidator, borrower, tokens);
    satisfy !lastReverted && token.balanceOf(psr) > psrBal0;
}
