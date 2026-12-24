// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.25;

import { CertoraComptroller } from "../munged/Comptroller.sol";
import { Action } from "../../../contracts/ComptrollerInterface.sol";

/// @notice The plain pool Comptroller with storage getters for the Certora specs. The getters have the same names
///         as in `SpokeComptrollerHarness`, so one spec runs on both. They only read storage. The base is the
///         Certora copy in `munged/`, which differs only in how `getAssetsIn` sizes its result.
contract ComptrollerHarness is CertoraComptroller {
    constructor(address poolRegistry_) CertoraComptroller(poolRegistry_) {}

    function marketListed(address vToken) external view returns (bool) {
        return markets[vToken].isListed;
    }

    function marketCF(address vToken) external view returns (uint256) {
        return markets[vToken].collateralFactorMantissa;
    }

    function marketLT(address vToken) external view returns (uint256) {
        return markets[vToken].liquidationThresholdMantissa;
    }

    function membership(address vToken, address account) external view returns (bool) {
        return markets[vToken].accountMembership[account];
    }

    function assetsLength(address account) external view returns (uint256) {
        return accountAssets[account].length;
    }

    function assetAt(address account, uint256 i) external view returns (address) {
        return address(accountAssets[account][i]);
    }

    function allMarketsLength() external view returns (uint256) {
        return allMarkets.length;
    }

    function marketAt(uint256 i) external view returns (address) {
        return address(allMarkets[i]);
    }

    function actionPausedFlag(address market, uint8 action) external view returns (bool) {
        return _actionPaused[market][Action(action)];
    }

    function rewardsDistributorsLength() external view returns (uint256) {
        return rewardsDistributors.length;
    }

    function rewardsDistributorAt(uint256 i) external view returns (address) {
        return address(rewardsDistributors[i]);
    }

    function rewardsDistributorKnown(address distributor) external view returns (bool) {
        return rewardsDistributorExists[distributor];
    }

    /// @dev The incentive seize uses. The plain pool has one per pool; the spoke harness returns the market's own.
    function incentiveFor(address) external view returns (uint256) {
        return liquidationIncentiveMantissa;
    }
}
