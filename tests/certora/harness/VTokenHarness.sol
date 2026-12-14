// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.25;

import { IERC20Upgradeable } from "@openzeppelin/contracts-upgradeable/token/ERC20/IERC20Upgradeable.sol";
import { VToken } from "../../../contracts/VToken.sol";

/// @notice The market (`VToken`) with one-field getters for the Certora specs. Every getter reads storage or
///         state the public ABI does not expose; none adds logic.
contract VTokenHarness is VToken {
    constructor(
        bool timeBased_,
        uint256 blocksPerYear_,
        uint256 maxBorrowRateMantissa_
    ) VToken(timeBased_, blocksPerYear_, maxBorrowRateMantissa_) {}

    /// @dev `TimeManagerV8` reads the clock through an immutable function pointer set in the constructor. The Prover
    ///      does not run the constructor, so a call through it fails. This returns what the constructor picks.
    function getBlockNumberOrTimestamp() public view override returns (uint256) {
        return isTimeBased ? block.timestamp : block.number;
    }

    /// @dev The clock read through the original `TimeManagerV8` code, to show why the override above is needed
    function clockThroughPointer() external view returns (uint256) {
        return super.getBlockNumberOrTimestamp();
    }

    function accountTokensOf(address account) external view returns (uint256) {
        return accountTokens[account];
    }

    function borrowPrincipalOf(address account) external view returns (uint256) {
        return accountBorrows[account].principal;
    }

    function borrowInterestIndexOf(address account) external view returns (uint256) {
        return accountBorrows[account].interestIndex;
    }

    function notEntered() external view returns (bool) {
        return _notEntered;
    }

    function initialExchangeRate() external view returns (uint256) {
        return initialExchangeRateMantissa;
    }

    function maxBorrowRate() external view returns (uint256) {
        return MAX_BORROW_RATE_MANTISSA;
    }

    /// @dev The market's real balance of its underlying
    function underlyingBalance() external view returns (uint256) {
        return IERC20Upgradeable(underlying).balanceOf(address(this));
    }

    /// @dev Balance of the underlying held by `account`
    function underlyingBalanceOf(address account) external view returns (uint256) {
        return IERC20Upgradeable(underlying).balanceOf(account);
    }
}
