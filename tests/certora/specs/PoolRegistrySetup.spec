/*
 * Setup for the PoolRegistry specs. `currentContract` is develop `PoolRegistry`. Its pool directory is private, so
 * the ghosts below mirror it through storage hooks.
 *
 * Nothing is linked: a pool's Comptroller, a market and its underlying are addresses, and their state is the ghosts
 * below.
 * - Market views `comptroller()` and `underlying()`: fixed per market for the whole rule. `VToken` sets both only
 *   in `initialize` (VToken.sol:1579 and :1598) and has no setter for either.
 * - Comptroller `oracle()`: any address per Comptroller.
 * - Comptroller setters called by `addPool` and `addMarket` (`setCloseFactor`, `setLiquidationIncentive`,
 *   `setMinLiquidatableCollateral`, `supportMarket`, `setCollateralFactor`, `setMarketSupplyCaps`,
 *   `setMarketBorrowCaps`): each may revert, read from `comptrollerRevertsG`, for the Comptroller's own checks
 *   (bad value, already listed, missing ACM permission). They write no PoolRegistry storage. `supportMarket` is
 *   recorded so rules can see which Comptroller listed which market.
 * - Underlying token: a standard ERC20 over the ghost balances `tokenBalG` and allowances `tokenAllowanceG`.
 *   `transferFrom` moves exactly the amount asked or reverts; `approve` sets the allowance. The caller's own
 *   allowance to the registry is not modelled (a missing one is just a revert). Fee-on-transfer and other token
 *   models are covered by the VToken specs.
 * - `mintBehalf`: what `VToken.mintBehalf` does for the registry: pulls `amount` of the underlying from the caller
 *   against the allowance, and mints `amount * 1e18 / exchangeRate` vTokens to `minter`, the formula of
 *   `VToken._mintFresh` (VToken.sol:937). It may revert from `mintRevertsG` for the failures the ghosts do not
 *   model (comptroller `preMintHook`: paused, supply cap; accrual). Interest accrual is proved in the VToken specs.
 * - Access Control Manager: `aclAllowedG[caller]`. The signature string is not modelled: CVL cannot take a string, so
 *   `scripts/check_acl_strings.py` checks that each string names its own function.
 */

methods {
    // Public storage and views
    function getVTokenForAsset(address, address) external returns (address) envfree;
    function owner() external returns (address) envfree;
    function pendingOwner() external returns (address) envfree;
    function accessControlManager() external returns (address) envfree;

    // Market views
    function _.comptroller() external => vComptrollerG[calledContract] expect address;
    function _.underlying() external => vUnderlyingG[calledContract] expect address;

    // Comptroller
    function _.oracle() external => oracleG[calledContract] expect address;
    function _.setCloseFactor(uint256) external => comptrollerCallCVL(calledContract) expect void;
    function _.setLiquidationIncentive(uint256) external => comptrollerCallCVL(calledContract) expect void;
    function _.setMinLiquidatableCollateral(uint256) external => comptrollerCallCVL(calledContract) expect void;
    function _.supportMarket(address vToken) external => supportMarketCVL(calledContract, vToken) expect void;
    function _.setCollateralFactor(address, uint256, uint256) external => comptrollerCallCVL(calledContract) expect void;
    function _.setMarketSupplyCaps(address[], uint256[]) external => comptrollerCallCVL(calledContract) expect void;
    function _.setMarketBorrowCaps(address[], uint256[]) external => comptrollerCallCVL(calledContract) expect void;

    // Market mint
    function _.mintBehalf(address minter, uint256 amount) external =>
        mintBehalfCVL(calledContract, minter, amount) expect uint256;

    // Underlying token
    function _.balanceOf(address account) external => tokenBalG[calledContract][account] expect uint256;
    function _.transferFrom(address from, address to, uint256 amount) external =>
        transferFromCVL(calledContract, from, to, amount) expect bool;
    function _.approve(address spender, uint256 amount) external =>
        approveCVL(calledContract, spender, amount) expect bool;

    // Access Control Manager
    function _.isAllowedToCall(address caller, string) external => aclAllowedG[caller] expect bool;
}

persistent ghost mapping(address => bool) aclAllowedG;

// ---------------------------------------------------------------- pool directory mirror

/// `_numberOfPools`, `_poolsByID`, and the creator and Comptroller of each `_poolByComptroller` record
ghost uint256 numberOfPoolsG {
    init_state axiom numberOfPoolsG == 0;
}
ghost mapping(uint256 => address) poolIdG {
    init_state axiom forall uint256 i. poolIdG[i] == 0;
}
ghost mapping(address => address) poolCreatorG {
    init_state axiom forall address c. poolCreatorG[c] == 0;
}
ghost mapping(address => address) poolComptrollerG {
    init_state axiom forall address c. poolComptrollerG[c] == 0;
}

hook Sload uint256 v _numberOfPools {
    require numberOfPoolsG == v;
}
hook Sstore _numberOfPools uint256 v {
    numberOfPoolsG = v;
}
hook Sload address v _poolsByID[KEY uint256 i] {
    require poolIdG[i] == v;
}
hook Sstore _poolsByID[KEY uint256 i] address v {
    poolIdG[i] = v;
}
hook Sload address v _poolByComptroller[KEY address c].creator {
    require poolCreatorG[c] == v;
}
hook Sstore _poolByComptroller[KEY address c].creator address v {
    poolCreatorG[c] = v;
}
hook Sload address v _poolByComptroller[KEY address c].comptroller {
    require poolComptrollerG[c] == v;
}
hook Sstore _poolByComptroller[KEY address c].comptroller address v {
    poolComptrollerG[c] = v;
}

// ---------------------------------------------------------------- markets and Comptrollers

persistent ghost mapping(address => address) vComptrollerG;
persistent ghost mapping(address => address) vUnderlyingG;
persistent ghost mapping(address => address) oracleG;
persistent ghost mapping(address => bool) comptrollerRevertsG;

/// `supportMarket` calls in this rule: how many, and the last Comptroller and market
ghost mathint supportCallsG {
    init_state axiom supportCallsG == 0;
}
ghost address supportComptrollerG;
ghost address supportMarketG;

function comptrollerCallCVL(address comptroller) {
    if (comptrollerRevertsG[comptroller]) {
        revert("comptroller rejected");
    }
}

function supportMarketCVL(address comptroller, address vToken) {
    comptrollerCallCVL(comptroller);
    supportCallsG = supportCallsG + 1;
    supportComptrollerG = comptroller;
    supportMarketG = vToken;
}

// ---------------------------------------------------------------- underlying token

ghost mapping(address => mapping(address => uint256)) tokenBalG;
ghost mapping(address => mapping(address => mapping(address => uint256))) tokenAllowanceG;
persistent ghost mapping(address => bool) tokenRevertsG;

function moveTokens(address token, address from, address to, uint256 amount) {
    if (tokenRevertsG[token] || tokenBalG[token][from] < amount) {
        revert("transfer failed");
    }
    if (from != to) {
        if (tokenBalG[token][to] + amount > max_uint256) {
            revert("balance overflow");
        }
        tokenBalG[token][from] = assert_uint256(tokenBalG[token][from] - amount);
        tokenBalG[token][to] = assert_uint256(tokenBalG[token][to] + amount);
    }
}

function transferFromCVL(address token, address from, address to, uint256 amount) returns bool {
    moveTokens(token, from, to, amount);
    return true;
}

function approveCVL(address token, address spender, uint256 amount) returns bool {
    if (tokenRevertsG[token]) {
        revert("approve failed");
    }
    tokenAllowanceG[token][currentContract][spender] = amount;
    return true;
}

// ---------------------------------------------------------------- market mint

ghost mapping(address => mapping(address => uint256)) vTokensG;
ghost mapping(address => uint256) vTotalSupplyG;
/// Exchange rate a mint uses (`_exchangeRateStored`: the initial rate while the market has no supply)
persistent ghost mapping(address => uint256) vRateG;
persistent ghost mapping(address => bool) mintRevertsG;

/// What the mints in this rule did: vTokens minted per market and receiver, and the number of mints
ghost mapping(address => mapping(address => mathint)) mintedG;
ghost mathint mintCallsG {
    init_state axiom mintCallsG == 0;
}

function mintBehalfCVL(address market, address minter, uint256 amount) returns uint256 {
    if (mintRevertsG[market] || minter == 0) {
        revert("mint failed");
    }
    address token = vUnderlyingG[market];
    // `_doTransferIn`: the market pulls from its caller against the caller's allowance
    if (tokenAllowanceG[token][currentContract][market] < amount) {
        revert("allowance");
    }
    tokenAllowanceG[token][currentContract][market] = assert_uint256(tokenAllowanceG[token][currentContract][market] - amount);
    moveTokens(token, currentContract, market, amount);

    // `div_(actualMintAmount, exchangeRate)` = amount * 1e18 / rate, reverting on overflow or a zero rate
    if (amount * 10^18 > max_uint256 || vRateG[market] == 0) {
        revert("mint math");
    }
    mathint minted = (amount * 10^18) / vRateG[market];
    if (vTotalSupplyG[market] + minted > max_uint256 || vTokensG[market][minter] + minted > max_uint256) {
        revert("mint overflow");
    }
    vTotalSupplyG[market] = assert_uint256(vTotalSupplyG[market] + minted);
    vTokensG[market][minter] = assert_uint256(vTokensG[market][minter] + minted);
    mintedG[market][minter] = mintedG[market][minter] + minted;
    mintCallsG = mintCallsG + 1;
    return 0;
}
