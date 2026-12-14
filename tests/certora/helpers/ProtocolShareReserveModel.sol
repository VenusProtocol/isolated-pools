// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.25;

/// @notice ProtocolShareReserve as a market sees it. The real `updateAssetsState` reads the Comptroller, the pool
///         registry and the asset balance and records its own totals; it never calls the market. The market never
///         reads that storage, so the model keeps none. The spec that checks the PSR never rejects the pool links the
///         real contract instead.
contract ProtocolShareReserveModel {
    function updateAssetsState(address, address, uint8) external {}
}
