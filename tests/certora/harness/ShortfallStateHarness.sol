// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.25;

import { ShortfallHarness } from "./ShortfallHarness.sol";
import { VToken } from "../../../contracts/VToken.sol";

/// @notice `ShortfallHarness` with one-field getters on an auction, for the Certora specs. They only read storage.
contract ShortfallStateHarness is ShortfallHarness {
    constructor(
        bool timeBased_,
        uint256 blocksPerYear_,
        uint256 nextBidderBlockOrTimestampLimit_,
        uint256 waitForFirstBidder_
    ) ShortfallHarness(timeBased_, blocksPerYear_, nextBidderBlockOrTimestampLimit_, waitForFirstBidder_) {}

    function auctionStatus(address comptroller) external view returns (uint8) {
        return uint8(auctions[comptroller].status);
    }

    function auctionType(address comptroller) external view returns (uint8) {
        return uint8(auctions[comptroller].auctionType);
    }

    function auctionStart(address comptroller) external view returns (uint256) {
        return auctions[comptroller].startBlockOrTimestamp;
    }

    function highestBidder(address comptroller) external view returns (address) {
        return auctions[comptroller].highestBidder;
    }

    function highestBidBps(address comptroller) external view returns (uint256) {
        return auctions[comptroller].highestBidBps;
    }

    function highestBidClock(address comptroller) external view returns (uint256) {
        return auctions[comptroller].highestBidBlockOrTimestamp;
    }

    function startBidBps(address comptroller) external view returns (uint256) {
        return auctions[comptroller].startBidBps;
    }

    function seizedRiskFund(address comptroller) external view returns (uint256) {
        return auctions[comptroller].seizedRiskFund;
    }

    function auctionMarketsLength(address comptroller) external view returns (uint256) {
        return auctions[comptroller].markets.length;
    }

    function auctionMarketAt(address comptroller, uint256 i) external view returns (address) {
        return address(auctions[comptroller].markets[i]);
    }

    function marketDebtOf(address comptroller, address market) external view returns (uint256) {
        return auctions[comptroller].marketDebt[VToken(market)];
    }

    function bidAmountOf(address comptroller, address market) external view returns (uint256) {
        return auctions[comptroller].bidAmount[VToken(market)];
    }
}
