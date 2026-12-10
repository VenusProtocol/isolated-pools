// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.25;

import { RewardsDistributor } from "../../../contracts/Rewards/RewardsDistributor.sol";

/// @notice RewardsDistributor with the clock read directly and getters for the Certora specs. Adds no logic.
///         The `*Of` getters read the state of the clock mode in use (block or timestamp).
contract RewardsDistributorHarness is RewardsDistributor {
    constructor(bool timeBased_, uint256 blocksPerYear_) RewardsDistributor(timeBased_, blocksPerYear_) {}

    /// @dev `TimeManagerV8` reads the clock through an immutable function pointer set in the constructor. The Prover
    ///      does not run the constructor, so a call through it fails. This returns what the constructor picks.
    function getBlockNumberOrTimestamp() public view override returns (uint256) {
        return isTimeBased ? block.timestamp : block.number;
    }

    function comptrollerAddress() external view returns (address) {
        return address(comptroller);
    }

    function supplyIndexOf(address vToken) external view returns (uint256) {
        return isTimeBased ? rewardTokenSupplyStateTimeBased[vToken].index : rewardTokenSupplyState[vToken].index;
    }

    function borrowIndexOf(address vToken) external view returns (uint256) {
        return isTimeBased ? rewardTokenBorrowStateTimeBased[vToken].index : rewardTokenBorrowState[vToken].index;
    }

    function supplyClockOf(address vToken) external view returns (uint256) {
        return
            isTimeBased ? rewardTokenSupplyStateTimeBased[vToken].timestamp : rewardTokenSupplyState[vToken].block;
    }

    function borrowClockOf(address vToken) external view returns (uint256) {
        return
            isTimeBased ? rewardTokenBorrowStateTimeBased[vToken].timestamp : rewardTokenBorrowState[vToken].block;
    }

    function supplyEndOf(address vToken) external view returns (uint256) {
        return
            isTimeBased
                ? rewardTokenSupplyStateTimeBased[vToken].lastRewardingTimestamp
                : rewardTokenSupplyState[vToken].lastRewardingBlock;
    }

    function borrowEndOf(address vToken) external view returns (uint256) {
        return
            isTimeBased
                ? rewardTokenBorrowStateTimeBased[vToken].lastRewardingTimestamp
                : rewardTokenBorrowState[vToken].lastRewardingBlock;
    }
}
