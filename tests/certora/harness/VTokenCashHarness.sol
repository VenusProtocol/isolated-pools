// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.25;

import { IERC20Upgradeable } from "@openzeppelin/contracts-upgradeable/token/ERC20/IERC20Upgradeable.sol";
import { VTokenHarness } from "./VTokenHarness.sol";

/// @notice `VTokenHarness` plus one getter the cash specs need: how much of the market's underlying a spender may
///         move with `transferFrom`
contract VTokenCashHarness is VTokenHarness {
    constructor(
        bool timeBased_,
        uint256 blocksPerYear_,
        uint256 maxBorrowRateMantissa_
    ) VTokenHarness(timeBased_, blocksPerYear_, maxBorrowRateMantissa_) {}

    function underlyingAllowanceTo(address spender) external view returns (uint256) {
        return IERC20Upgradeable(underlying).allowance(address(this), spender);
    }
}
