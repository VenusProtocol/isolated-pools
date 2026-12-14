/*
 * Shared setup for the RewardsDistributor specs. `currentContract` is `RewardsDistributorHarness`.
 *
 * - Markets: views read ghosts per market (`totalSupply`, `totalBorrows`, `borrowBalanceStored`, `borrowIndex`);
 *   `balanceOf` reads `tokenBalanceG`, the same map the reward token uses, per token contract.
 * - Reward token: a standard token in CVL. `transfer` moves `tokenBalanceG` exactly, reverts when the sender is short,
 *   and records what was sent.
 * - Comptroller: `isMarketListed` reads a ghost; `getAllMarkets` returns up to 2 markets (loop_iter 2).
 * - Access Control Manager: `aclAllowedG[caller]`. The signature string is not modelled: CVL cannot take a string, so
 *   `scripts/check_acl_strings.py` checks that each string names its own function.
 */

methods {
    function comptrollerAddress() external returns (address) envfree;
    function supplyIndexOf(address) external returns (uint256) envfree;
    function borrowIndexOf(address) external returns (uint256) envfree;
    function supplyClockOf(address) external returns (uint256) envfree;
    function borrowClockOf(address) external returns (uint256) envfree;
    function supplyEndOf(address) external returns (uint256) envfree;
    function borrowEndOf(address) external returns (uint256) envfree;

    function isTimeBased() external returns (bool) envfree;
    function rewardToken() external returns (address) envfree;
    function rewardTokenAccrued(address) external returns (uint256) envfree;
    function rewardTokenSupplySpeeds(address) external returns (uint256) envfree;
    function rewardTokenBorrowSpeeds(address) external returns (uint256) envfree;
    function rewardTokenSupplierIndex(address, address) external returns (uint256) envfree;
    function rewardTokenBorrowerIndex(address, address) external returns (uint256) envfree;
    function rewardTokenContributorSpeeds(address) external returns (uint256) envfree;
    function lastContributorBlock(address) external returns (uint256) envfree;
    function rewardTokenSupplyState(address) external returns (uint224, uint32, uint32) envfree;
    function rewardTokenBorrowState(address) external returns (uint224, uint32, uint32) envfree;
    function rewardTokenSupplyStateTimeBased(address) external returns (uint224, uint256, uint256) envfree;
    function rewardTokenBorrowStateTimeBased(address) external returns (uint224, uint256, uint256) envfree;
    function maxLoopsLimit() external returns (uint256) envfree;
    function owner() external returns (address) envfree;
    function pendingOwner() external returns (address) envfree;
    function accessControlManager() external returns (address) envfree;

    // Markets
    function _.totalSupply() external => vTotalSupplyG[calledContract] expect uint256;
    function _.totalBorrows() external => vTotalBorrowsG[calledContract] expect uint256;
    function _.borrowBalanceStored(address account) external => vBorrowsG[calledContract][account] expect uint256;
    function _.borrowIndex() external => vBorrowIndexG[calledContract] expect uint256;
    function _.balanceOf(address account) external => tokenBalanceG[calledContract][account] expect uint256;

    // Reward token
    function _.transfer(address to, uint256 amount) external => transferCVL(calledContract, to, amount) expect bool;

    // Comptroller
    function _.isMarketListed(address market) external => listedG[market] expect bool;
    function _.getAllMarkets() external => allMarketsCVL() expect address[];

    // Access Control Manager
    function _.isAllowedToCall(address caller, string) external => aclAllowedG[caller] expect bool;
}

definition DOUBLE() returns mathint = 10^36;
definition EXP() returns mathint = 10^18;

persistent ghost mapping(address => bool) aclAllowedG;
persistent ghost mapping(address => bool) listedG;

ghost mapping(address => uint256) vTotalSupplyG;
ghost mapping(address => uint256) vTotalBorrowsG;
ghost mapping(address => mapping(address => uint256)) vBorrowsG;
ghost mapping(address => uint256) vBorrowIndexG;

/// Balance per token contract and account: market vTokens and the reward token
ghost mapping(address => mapping(address => uint256)) tokenBalanceG;
/// Reward token sent by this contract in this call, per token and receiver
ghost mapping(address => mapping(address => mathint)) sentG;

function transferCVL(address token, address to, uint256 amount) returns bool {
    if (tokenBalanceG[token][currentContract] < amount) {
        revert("transfer: balance too low");
    }
    if (to != currentContract) {
        require tokenBalanceG[token][to] + amount <= max_uint256; // Bound: a token's total supply fits in uint256
        tokenBalanceG[token][currentContract] = assert_uint256(tokenBalanceG[token][currentContract] - amount);
        tokenBalanceG[token][to] = assert_uint256(tokenBalanceG[token][to] + amount);
    }
    sentG[token][to] = sentG[token][to] + amount;
    return true;
}

/// Bound: loop_iter 2 checks at most 2 markets per pool
function allMarketsCVL() returns address[] {
    address[] ms;
    require ms.length <= 2;
    return ms;
}

/// The clock this contract reads, in its own mode
function nowOf(env e) returns mathint {
    return isTimeBased() ? to_mathint(e.block.timestamp) : to_mathint(e.block.number);
}

/// Bound: the stored clocks are never ahead of the current one (time does not go back; every write stores the
/// current clock or the end date, which is passed)
function clockSane(env e, address m) {
    require to_mathint(supplyClockOf(m)) <= nowOf(e) && to_mathint(borrowClockOf(m)) <= nowOf(e);
    require !isTimeBased() => e.block.number < 2^32;
}
