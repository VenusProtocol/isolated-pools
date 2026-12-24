/*
 * Oracle summaries, shared by every spec whose code reads a price.
 *
 * - `getUnderlyingPrice` (ResilientOracle spot price): any value per market, including 0, which the code must treat
 *   as an error. Fixed within one rule, so two reads in one call agree. A read made before the market's price was
 *   pushed in this call is recorded, so rules can check the refresh came first.
 * - `updatePrice` (ResilientOracle) and `updateProtectionState` (deviation bounded oracle): change no state the
 *   specs read. Each may revert, read from a ghost, because a real oracle update can fail and that failure blocks
 *   the action calling it. The call is recorded so rules can check a refresh happened. The real protection update
 *   can move a market's bounded prices, so on spoke pools the rules hold only for bounded prices that the call
 *   does not move.
 * - `getBoundedPricesView` (spoke pools only): a collateral price and a debt price per market, any values. A read
 *   made before the market's protection state was updated in this call is recorded the same way.
 */

methods {
    function _.getUnderlyingPrice(address vToken) external => spotPriceCVL(vToken) expect uint256;
    function _.updatePrice(address vToken) external => updatePriceCVL(vToken) expect void;
    function _.getBoundedPricesView(address vToken) external => boundedPricesCVL(vToken) expect (uint256, uint256);
    function _.updateProtectionState(address vToken) external => updateProtectionCVL(vToken) expect void;
}

persistent ghost mapping(address => uint256) spotPriceG;
persistent ghost mapping(address => uint256) boundedCollateralPriceG;
persistent ghost mapping(address => uint256) boundedDebtPriceG;

/// Whether an oracle update for a market fails
persistent ghost mapping(address => bool) priceUpdateRevertsG;

/// Markets whose price was pushed in this call, and markets whose protection state was updated
ghost mapping(address => bool) priceUpdatedG;
ghost mapping(address => bool) protectionUpdatedG;

/// Markets whose spot price was read before its price was pushed in this call, and markets whose bounded prices were
/// read before its protection state was updated. They only record; no summary reads them.
ghost mapping(address => bool) spotReadBeforeUpdateG;
ghost mapping(address => bool) boundedReadBeforeProtectionG;

function spotPriceCVL(address vToken) returns uint256 {
    if (!priceUpdatedG[vToken]) {
        spotReadBeforeUpdateG[vToken] = true;
    }
    return spotPriceG[vToken];
}

function updatePriceCVL(address vToken) {
    if (priceUpdateRevertsG[vToken]) {
        revert("oracle update failed");
    }
    priceUpdatedG[vToken] = true;
}

function updateProtectionCVL(address vToken) {
    if (priceUpdateRevertsG[vToken]) {
        revert("protection update failed");
    }
    protectionUpdatedG[vToken] = true;
}

function boundedPricesCVL(address vToken) returns (uint256, uint256) {
    if (!protectionUpdatedG[vToken]) {
        boundedReadBeforeProtectionG[vToken] = true;
    }
    return (boundedCollateralPriceG[vToken], boundedDebtPriceG[vToken]);
}
