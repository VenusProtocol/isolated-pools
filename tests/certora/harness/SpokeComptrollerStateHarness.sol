// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.25;

import { SpokeComptrollerHarness } from "./SpokeComptrollerHarness.sol";

/// @notice SpokeComptrollerHarness with a getter for the pool-wide liquidation incentive. Reads storage only.
contract SpokeComptrollerStateHarness is SpokeComptrollerHarness {
    constructor(address poolRegistry_) SpokeComptrollerHarness(poolRegistry_) {}

    function poolIncentive() external view returns (uint256) {
        return _poolLiquidationIncentiveMantissa;
    }
}
