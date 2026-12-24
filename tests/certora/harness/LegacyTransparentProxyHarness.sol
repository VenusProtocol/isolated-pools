// SPDX-License-Identifier: MIT
pragma solidity 0.8.25;

import { TransparentUpgradeableProxy } from "hardhat-deploy/solc_0.8/openzeppelin/proxy/transparent/TransparentUpgradeableProxy.sol";

/// @notice The hardhat-deploy `TransparentUpgradeableProxy` in front of PoolRegistry, Shortfall and the
///         RewardsDistributors on BNB Chain, Ethereum, Arbitrum and opBNB, with getters for its EIP-1967 slots. The
///         proxy's own `admin()` and `implementation()` forward non-admin callers, so they cannot be used as plain
///         reads. The getters only read.
contract LegacyTransparentProxyHarness is TransparentUpgradeableProxy {
    constructor(
        address logic,
        address admin_,
        bytes memory data
    ) payable TransparentUpgradeableProxy(logic, admin_, data) {}

    function implementationSlot() external view returns (address) {
        return _implementation();
    }

    function adminSlot() external view returns (address) {
        return _getAdmin();
    }
}
