// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.25;

import { ERC20Standard } from "./TokenModels.sol";

/// @notice A second standard token, so a spec can link two tokens with separate balances (the Shortfall specs use it
///         as the risk fund's base asset, next to the market underlying)
contract BaseAssetToken is ERC20Standard {

}
