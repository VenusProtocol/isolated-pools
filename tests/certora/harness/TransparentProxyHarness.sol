// SPDX-License-Identifier: MIT
pragma solidity 0.8.25;

import { OptimizedTransparentUpgradeableProxy } from "hardhat-deploy/solc_0.8/proxy/OptimizedTransparentUpgradeableProxy.sol";
import { StorageSlot } from "hardhat-deploy/solc_0.8/openzeppelin/utils/StorageSlot.sol";

/// @notice The transparent proxy that fronts PoolRegistry and Shortfall, with getters for its EIP-1967 slots and its
///         immutable admin. The proxy's own `admin()` and `implementation()` forward non-admin callers, so they
///         cannot be used as plain reads. The getters only read.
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
