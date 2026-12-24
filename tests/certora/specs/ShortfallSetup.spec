import "OracleSummaries.spec";

/*
 * Shared setup for the Shortfall specs. `currentContract` is `ShortfallStateHarness` (develop `Shortfall`).
 *
 * - Tokens: in an auction set up by `auctionShape`, the market at index 0 has underlying `tokenT` (ERC20Standard), the
 *   market at index 1 has `tokenT2` (MarketToken2), and the risk fund's base asset is `tokenB` (BaseAssetToken). All
 *   three are real token code at distinct addresses (separate contracts in the scene), so balances move exactly as
 *   transfers say. No fee on transfer: the exact-amount rules assume the token delivers what is asked. Calls on a
 *   token address go to one of the three models. The base asset is never also a market's underlying here, so the
 *   solvency rules do not cover a pool where it is (on mainnet, USDT can be both).
 * - Pool registry `getPoolByComptroller`: returns the pool of a registered comptroller, else an empty pool.
 * - Comptroller: `getAllMarkets` returns up to 2 distinct markets (loop_iter 2); `oracle` reads a ghost.
 * - Market: `badDebt` reads a ghost. `badDebtRecovered` applies `VToken.badDebtRecovered`: reverts unless this
 *   Shortfall is the market's shortfall and the amount is at most the bad debt, then lowers the bad debt.
 *   Each recovery is recorded.
 * - Oracle: `OracleSummaries.spec`, plus `updateAssetPrice` (may revert from a ghost) and `getPrice` (any value).
 * - Risk fund: `convertibleBaseAsset` is `tokenB`. `transferReserveForAuction` applies `RiskFundV2`: reverts if this
 *   Shortfall is not its shortfall or the pool reserve is short, then sends exactly `amount` of `tokenB` from the
 *   risk fund to this Shortfall and returns `amount`.
 * - Access Control Manager: `aclAllowedG[caller]`. The signature string is not modelled: CVL cannot take a string, so
 *   `scripts/check_acl_strings.py` checks that each string names its own function.
 */

using ERC20Standard as tokenT;
using MarketToken2 as tokenT2;
using BaseAssetToken as tokenB;

methods {
    // Harness getters
    function auctionStatus(address) external returns (uint8) envfree;
    function auctionType(address) external returns (uint8) envfree;
    function auctionStart(address) external returns (uint256) envfree;
    function highestBidder(address) external returns (address) envfree;
    function highestBidBps(address) external returns (uint256) envfree;
    function highestBidClock(address) external returns (uint256) envfree;
    function startBidBps(address) external returns (uint256) envfree;
    function seizedRiskFund(address) external returns (uint256) envfree;
    function auctionMarketsLength(address) external returns (uint256) envfree;
    function auctionMarketAt(address, uint256) external returns (address) envfree;
    function marketDebtOf(address, address) external returns (uint256) envfree;
    function bidAmountOf(address, address) external returns (uint256) envfree;

    // Public storage
    function tokenDebt(address, address) external returns (uint256) envfree;
    function totalTokenDebt(address) external returns (uint256) envfree;
    function poolRegistry() external returns (address) envfree;
    function riskFund() external returns (address) envfree;
    function minimumPoolBadDebt() external returns (uint256) envfree;
    function incentiveBps() external returns (uint256) envfree;
    function nextBidderBlockLimit() external returns (uint256) envfree;
    function auctionsPaused() external returns (bool) envfree;
    function waitForFirstBidder() external returns (uint256) envfree;
    function owner() external returns (address) envfree;
    function pendingOwner() external returns (address) envfree;
    function accessControlManager() external returns (address) envfree;
    function isTimeBased() external returns (bool) envfree;

    function tokenT.balanceOf(address) external returns (uint256) envfree;
    function tokenT2.balanceOf(address) external returns (uint256) envfree;
    function tokenB.balanceOf(address) external returns (uint256) envfree;

    // Token calls on an address
    function _.transfer(address, uint256) external => DISPATCHER(true);
    function _.transferFrom(address, address, uint256) external => DISPATCHER(true);
    function _.balanceOf(address) external => DISPATCHER(true);

    // Pool registry and Comptroller
    function _.getPoolByComptroller(address comptroller) external => poolCVL(comptroller) expect PoolRegistryInterface.VenusPool;
    function _.getAllMarkets() external => allMarketsCVL() expect address[];
    function _.oracle() external => poolOracleG[calledContract] expect address;

    // Market
    function _.underlying() external => underlyingG[calledContract] expect address;
    function _.badDebt() external => vBadDebtG[calledContract] expect uint256;
    function _.badDebtRecovered(uint256 amount) external => badDebtRecoveredCVL(calledContract, amount) expect void;

    // Oracle, base asset
    function _.updateAssetPrice(address asset) external => updateAssetPriceCVL(asset) expect void;
    function _.getPrice(address asset) external => assetPriceG[asset] expect uint256;

    // Risk fund
    function _.convertibleBaseAsset() external => baseAssetCVL() expect address;
    function _.getPoolsBaseAssetReserves(address comptroller) external => poolReservesG[comptroller] expect uint256;
    function _.transferReserveForAuction(address comptroller, uint256 amount) external =>
        transferReserveCVL(calledContract, comptroller, amount) expect uint256;

    // Access Control Manager
    function _.isAllowedToCall(address caller, string) external => aclAllowedG[caller] expect bool;
}

definition NOT_STARTED() returns uint8 = 0;
definition STARTED() returns uint8 = 1;
definition ENDED() returns uint8 = 2;
definition LARGE_POOL_DEBT() returns uint8 = 0;
definition LARGE_RISK_FUND() returns uint8 = 1;
definition MAX_BPS() returns mathint = 10000;

persistent ghost mapping(address => bool) aclAllowedG;

/// Each market's underlying token, fixed for the market's life
persistent ghost mapping(address => address) underlyingG;

/// Comptrollers listed in the pool registry
persistent ghost mapping(address => bool) poolRegisteredG;
persistent ghost mapping(address => address) poolOracleG;

ghost mapping(address => uint256) vBadDebtG;
/// The shortfall contract each market accepts recoveries from
persistent ghost mapping(address => address) vShortfallG;
/// Bad debt recovered per market in this call
ghost mapping(address => mathint) recoveredG;

persistent ghost mapping(address => bool) assetPriceRevertsG;
persistent ghost mapping(address => uint256) assetPriceG;

ghost mapping(address => uint256) poolReservesG;
/// The shortfall contract the risk fund pays
persistent ghost mapping(address => address) riskFundShortfallG;

function poolCVL(address comptroller) returns PoolRegistryInterface.VenusPool {
    PoolRegistryInterface.VenusPool pool;
    require pool.comptroller == (poolRegisteredG[comptroller] ? comptroller : 0);
    return pool;
}

/// A market of the pool is a VToken: not this Shortfall and not one of the tokens
function isMarketAddress(address m) returns bool {
    return m != currentContract && m != tokenT && m != tokenT2 && m != tokenB;
}

/// Bound: loop_iter 2 checks at most 2 markets per pool; the Comptroller lists each market once
function allMarketsCVL() returns address[] {
    address[] ms;
    require ms.length <= 2;
    require ms.length >= 1 => isMarketAddress(ms[0]);
    require ms.length == 2 => isMarketAddress(ms[1]) && ms[0] != ms[1];
    return ms;
}

function baseAssetCVL() returns address {
    return tokenB;
}

function badDebtRecoveredCVL(address market, uint256 amount) {
    if (vShortfallG[market] != currentContract || amount > vBadDebtG[market]) {
        revert("recovery rejected");
    }
    vBadDebtG[market] = assert_uint256(vBadDebtG[market] - amount);
    recoveredG[market] = recoveredG[market] + amount;
}

function updateAssetPriceCVL(address asset) {
    if (assetPriceRevertsG[asset]) {
        revert("oracle update failed");
    }
}

function transferReserveCVL(address fund, address comptroller, uint256 amount) returns uint256 {
    if (riskFundShortfallG[fund] != currentContract || amount > poolReservesG[comptroller]) {
        revert("risk fund rejected");
    }
    poolReservesG[comptroller] = assert_uint256(poolReservesG[comptroller] - amount);
    env eFund;
    require eFund.msg.sender == fund;
    require eFund.msg.value == 0;
    tokenB.transfer(eFund, currentContract, amount);
    return amount;
}

/// Shape of an auction already in storage, the same bound `allMarketsCVL` puts on a new one. The two markets hold
/// different underlyings, so paying one market's amount in the other market's token is visible.
function auctionShape(address c) {
    uint256 n = auctionMarketsLength(c);
    require n <= 2;
    require n >= 1 => isMarketAddress(auctionMarketAt(c, 0)) && underlyingG[auctionMarketAt(c, 0)] == tokenT;
    require n == 2 => isMarketAddress(auctionMarketAt(c, 1)) && auctionMarketAt(c, 0) != auctionMarketAt(c, 1) &&
        underlyingG[auctionMarketAt(c, 1)] == tokenT2;
}

/// Balance of `a` in the underlying of the market at index `i` of a shaped auction
function marketTokenBalance(uint256 i, address a) returns mathint {
    if (i == 0) {
        return tokenT.balanceOf(a);
    }
    return tokenT2.balanceOf(a);
}

/// Tokens Shortfall holds for the current bidder of pool `c` in the market at index `i`
function liveBidAt(address c, uint256 i) returns mathint {
    if (auctionStatus(c) != STARTED() || highestBidder(c) == 0 || auctionMarketsLength(c) <= i) {
        return 0;
    }
    return bidAmountOf(c, auctionMarketAt(c, i));
}

/// Tokens Shortfall holds for the current bidder of pool `c`, over all its markets
function liveBids(address c) returns mathint {
    return liveBidAt(c, 0) + liveBidAt(c, 1);
}

/// The four calls that act on one pool's auction, called on pool `c`
function callOnPool(env e, method f, address c) {
    if (f.selector == sig:placeBid(address, uint256, uint256).selector) {
        uint256 bps;
        uint256 start;
        placeBid(e, c, bps, start);
    } else if (f.selector == sig:closeAuction(address).selector) {
        closeAuction(e, c);
    } else if (f.selector == sig:startAuction(address).selector) {
        startAuction(e, c);
    } else {
        restartAuction(e, c);
    }
}

definition isPoolCall(method f) returns bool =
    f.selector == sig:placeBid(address, uint256, uint256).selector ||
    f.selector == sig:closeAuction(address).selector ||
    f.selector == sig:startAuction(address).selector ||
    f.selector == sig:restartAuction(address).selector;

/// Bound: the deploying proxy runs `initialize` once, before any other call
definition notInitializer(method f) returns bool = f.selector != sig:initialize(address, uint256, address).selector;
