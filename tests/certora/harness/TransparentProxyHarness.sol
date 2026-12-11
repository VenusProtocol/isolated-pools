// SPDX-License-Identifier: MIT
pragma solidity 0.8.25;

import { OptimizedTransparentUpgradeableProxy } from "hardhat-deploy/solc_0.8/proxy/OptimizedTransparentUpgradeableProxy.sol";
import { StorageSlot } from "hardhat-deploy/solc_0.8/openzeppelin/utils/StorageSlot.sol";

/// @notice The optimized transparent proxy, with an immutable admin, in front of SpokePoolRegistry on BNB Chain
///         (mainnet and testnet), PoolRegistry on Base, OP, Unichain and zkSync, and RewardsDistributor on Base
///         Sepolia, OP Sepolia, Unichain and zkSync. The PoolRegistry, Shortfall and RewardsDistributor proxies on BNB
///         Chain use the legacy proxy in `LegacyTransparentProxyHarness`. The proxy's own `admin()` and
///         `implementation()` forward non-admin callers, so they cannot be used as plain reads. The getters only read.
contract TransparentProxyHarness is OptimizedTransparentUpgradeableProxy {
    constructor(
        address logic,
        address admin_,
        bytes memory data
    ) payable OptimizedTransparentUpgradeableProxy(logic, admin_, data) {}

    function implementationSlot() external view returns (address) {
        return _implementation();
    }

    function adminSlot() external view returns (address) {
        return StorageSlot.getAddressSlot(_ADMIN_SLOT).value;
    }

    function immutableAdmin() external view returns (address) {
        return _getAdmin();
    }
}
