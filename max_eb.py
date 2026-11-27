"""EIP-7251: increase the maximum effective balance (Pectra) simulator.

Pure-Python model of the Electra changes to validator balances:

* ``MIN_ACTIVATION_BALANCE`` stays 32 ETH, but compounding validators
  (withdrawal credentials starting with ``0x02``) may hold an effective
  balance up to ``MAX_EFFECTIVE_BALANCE_ELECTRA`` = 2048 ETH instead of
  the old 32 ETH cap.
* Effective balance is always rounded down to a whole ETH
  (``EFFECTIVE_BALANCE_INCREMENT`` = 1 ETH).
* Consolidation: one validator's whole balance moves into another
  (compounding) validator and the source exits.
* Partial-withdrawal sweeps skim any balance above a validator's own
  maximum effective balance, up to ``MAX_WITHDRAWALS_PER_PAYLOAD``
  withdrawals per block.

All amounts are in gwei unless a name says ``_eth``.

>>> v = Validator("0xaa", balance_eth=40)
>>> v.effective_balance_eth
32
>>> v.deposit_eth(2000)
32
>>> v.switch_to_compounding()
True
>>> v.effective_balance_eth
2040
"""

import sys

GWEI_PER_ETH = 10 ** 9
EFFECTIVE_BALANCE_INCREMENT = 1 * GWEI_PER_ETH          # 1 ETH
MIN_ACTIVATION_BALANCE = 32 * GWEI_PER_ETH               # 32 ETH
MAX_EFFECTIVE_BALANCE = 32 * GWEI_PER_ETH                # pre-Electra cap
MAX_EFFECTIVE_BALANCE_ELECTRA = 2048 * GWEI_PER_ETH      # EIP-7251 cap
MAX_WITHDRAWALS_PER_PAYLOAD = 16
MAX_PER_EPOCH_ACTIVATION_CHURN_LIMIT = 8
FAR_FUTURE_EPOCH = 2 ** 64 - 1


def has_compounding_credentials(withdrawal_credentials):
    """True when the credentials start with the 0x02 compounding prefix.

    >>> has_compounding_credentials("0x02" + "00" * 31)
    True
    >>> has_compounding_credentials("0x01" + "00" * 31)
    False
    >>> has_compounding_credentials("0x00" + "00" * 31)
    False
    """
    return withdrawal_credentials.startswith("0x02")


def max_effective_balance(withdrawal_credentials):
    """A validator's effective-balance cap from its credential type.

    >>> max_effective_balance("0x02" + "00" * 31) == MAX_EFFECTIVE_BALANCE_ELECTRA
    True
    >>> max_effective_balance("0x01" + "00" * 31) == MAX_EFFECTIVE_BALANCE
    True
    """
    if has_compounding_credentials(withdrawal_credentials):
        return MAX_EFFECTIVE_BALANCE_ELECTRA
    return MAX_EFFECTIVE_BALANCE


def effective_balance(balance_gwei, withdrawal_credentials):
    """Effective balance: balance rounded down to whole ETH, capped.

    >>> effective_balance(40 * GWEI_PER_ETH, "0x01" + "00" * 31) == 32 * GWEI_PER_ETH
    True
    >>> effective_balance(2040 * GWEI_PER_ETH + 123, "0x02" + "00" * 31) == 2040 * GWEI_PER_ETH
    True
    >>> effective_balance(3000 * GWEI_PER_ETH, "0x02" + "00" * 31) == 2048 * GWEI_PER_ETH
    True
    >>> effective_balance(31 * GWEI_PER_ETH, "0x02" + "00" * 31)
    31000000000
    """
    rounded = balance_gwei - (balance_gwei % EFFECTIVE_BALANCE_INCREMENT)
    return min(rounded, max_effective_balance(withdrawal_credentials))


def activation_churn_limit(active_validator_count):
    """Per-epoch activation churn limit (Electra raised the floor to 8).

    >>> activation_churn_limit(100)
    8
    >>> activation_churn_limit(700000)
    10
    """
    return max(MAX_PER_EPOCH_ACTIVATION_CHURN_LIMIT,
               active_validator_count // 65536)


class Validator:
    """One beacon-chain validator, tracked by balance and credentials."""

    def __init__(self, pubkey, balance_eth=0, compounding=False,
                 withdrawal_credentials=None):
        self.pubkey = pubkey
        if withdrawal_credentials is None:
            prefix = "0x02" if compounding else "0x01"
            withdrawal_credentials = prefix + "00" * 31
        self.withdrawal_credentials = withdrawal_credentials
        self.balance = int(balance_eth * GWEI_PER_ETH)
        self.exit_epoch = FAR_FUTURE_EPOCH
        self.withdrawable_epoch = FAR_FUTURE_EPOCH
        self.slashed = False

    @property
    def compounding(self):
        """Whether this validator opted into compounding credentials."""
        return has_compounding_credentials(self.withdrawal_credentials)

    @property
    def max_effective_balance(self):
        """This validator's own effective-balance cap, in gwei."""
        return max_effective_balance(self.withdrawal_credentials)

    @property
    def effective_balance(self):
        """Current effective balance, in gwei."""
        return effective_balance(self.balance, self.withdrawal_credentials)

    @property
    def effective_balance_eth(self):
        """Current effective balance, in whole ETH."""
        return self.effective_balance // GWEI_PER_ETH

    @property
    def is_active(self):
        """Active = not exited and not slashed out of the set."""
        return self.exit_epoch == FAR_FUTURE_EPOCH and not self.slashed

    @property
    def excess_balance(self):
        """Balance above the validator's own cap (0 when under it), gwei.

        >>> Validator("0xaa", 40, compounding=True).excess_balance
        0
        >>> Validator("0xaa", 2100, compounding=True).excess_balance == 52 * GWEI_PER_ETH
        True
        >>> Validator("0xaa", 40).excess_balance == 8 * GWEI_PER_ETH
        True
        """
        return max(0, self.balance - self.max_effective_balance)

    def deposit_eth(self, amount_eth):
        """Add funds; returns the new effective balance in whole ETH.

        >>> v = Validator("0xaa", 32)
        >>> v.deposit_eth(8)
        32
        >>> v.balance // GWEI_PER_ETH
        40
        """
        self.balance += int(amount_eth * GWEI_PER_ETH)
        return self.effective_balance_eth

    def switch_to_compounding(self):
        """Opt a 0x01 validator into 0x02 compounding credentials.

        Only the prefix changes; the balance is untouched, so the
        effective balance can jump from 32 ETH up to the 2048 ETH cap.

        >>> v = Validator("0xaa", 500)
        >>> v.effective_balance_eth
        32
        >>> v.switch_to_compounding()
        True
        >>> v.effective_balance_eth
        500
        """
        if self.compounding:
            return False
        self.withdrawal_credentials = (
            "0x02" + self.withdrawal_credentials[4:])
        return True

    def __repr__(self):  # pragma: no cover - debugging aid
        return ("Validator(%r, balance=%d ETH, eff=%d ETH, %s)" % (
            self.pubkey, self.balance // GWEI_PER_ETH,
            self.effective_balance_eth,
            "compounding" if self.compounding else "classic"))


class BeaconState:
    """A tiny registry of validators with EIP-7251 operations."""

    def __init__(self):
        self.validators = []
        self.pending_consolidations = []  # (source_index, target_index)

    def add_validator(self, pubkey, balance_eth=32, compounding=False):
        """Register a validator; returns its index.

        >>> s = BeaconState()
        >>> s.add_validator("0x01", 32)
        0
        >>> s.add_validator("0x02", 2048, compounding=True)
        1
        """
        self.validators.append(
            Validator(pubkey, balance_eth, compounding))
        return len(self.validators) - 1

    def active_validators(self):
        """Validators currently in the active set.

        >>> s = BeaconState()
        >>> s.add_validator("0x01", 32)
        0
        >>> s.add_validator("0x02", 32)
        1
        >>> len(s.active_validators())
        2
        """
        return [v for v in self.validators if v.is_active]

    def total_effective_balance_eth(self):
        """Sum of effective balances across the active set, in ETH.

        >>> s = BeaconState()
        >>> s.add_validator("0x01", 40)
        0
        >>> s.add_validator("0x02", 100, compounding=True)
        1
        >>> s.total_effective_balance_eth()
        132
        """
        return sum(v.effective_balance_eth
                   for v in self.active_validators())

    def request_consolidation(self, source_index, target_index):
        """Queue a consolidation request; validates the EIP-7251 rules.

        The source and target must be distinct active validators and the
        target must have compounding (0x02) credentials.

        >>> s = BeaconState()
        >>> a = s.add_validator("0xaa", 32)
        >>> b = s.add_validator("0xbb", 64, compounding=True)
        >>> s.request_consolidation(a, b)
        >>> s.request_consolidation(a, a)
        Traceback (most recent call last):
        ...
        ValueError: source and target must be different validators
        >>> s.request_consolidation(b, a)
        Traceback (most recent call last):
        ...
        ValueError: consolidation target must have compounding (0x02) credentials
        """
        source = self.validators[source_index]
        target = self.validators[target_index]
        if source_index == target_index:
            raise ValueError(
                "source and target must be different validators")
        if not source.is_active or not target.is_active:
            raise ValueError("source and target must both be active")
        if source.exit_epoch != FAR_FUTURE_EPOCH:
            raise ValueError("source has already initiated exit")
        if not target.compounding:
            raise ValueError(
                "consolidation target must have compounding (0x02) "
                "credentials")
        self.pending_consolidations.append((source_index, target_index))

    def process_consolidations(self, epoch):
        """Apply queued consolidations: move the source balance to the
        target and exit the source. Returns the number processed.

        >>> s = BeaconState()
        >>> a = s.add_validator("0xaa", 32)
        >>> b = s.add_validator("0xbb", 64, compounding=True)
        >>> s.request_consolidation(a, b)
        >>> s.process_consolidations(epoch=10)
        1
        >>> s.validators[b].balance // GWEI_PER_ETH
        96
        >>> s.validators[a].is_active
        False
        >>> s.validators[a].balance
        0
        """
        processed = 0
        for source_index, target_index in self.pending_consolidations:
            source = self.validators[source_index]
            target = self.validators[target_index]
            target.balance += source.balance
            source.balance = 0
            source.exit_epoch = epoch
            source.withdrawable_epoch = epoch + 1
            processed += 1
        self.pending_consolidations = []
        return processed

    def sweep_excess_balances(self):
        """Partial-withdrawal sweep: skim balances above each validator's
        own cap, at most ``MAX_WITHDRAWALS_PER_PAYLOAD`` validators per
        block. Returns ``[(pubkey, withdrawn_gwei), ...]``.

        >>> s = BeaconState()
        >>> s.add_validator("0xaa", 40)
        0
        >>> s.add_validator("0xbb", 2100, compounding=True)
        1
        >>> s.add_validator("0xcc", 32)
        2
        >>> [(pk, w // GWEI_PER_ETH) for pk, w in s.sweep_excess_balances()]
        [('0xaa', 8), ('0xbb', 52)]
        >>> s.validators[0].balance // GWEI_PER_ETH
        32
        """
        withdrawals = []
        for v in self.validators:
            if len(withdrawals) >= MAX_WITHDRAWALS_PER_PAYLOAD:
                break
            if not v.is_active or v.excess_balance == 0:
                continue
            amount = v.excess_balance
            v.balance -= amount
            withdrawals.append((v.pubkey, amount))
        return withdrawals


def demo():
    """Consolidate three 32 ETH validators into one compounding validator."""
    state = BeaconState()
    target = state.add_validator("0xtarget", 32, compounding=True)
    sources = [state.add_validator("0xsrc%d" % i, 32) for i in range(3)]
    for src in sources:
        state.request_consolidation(src, target)
    state.process_consolidations(epoch=100)
    v = state.validators[target]
    print("target balance: %d ETH" % (v.balance // GWEI_PER_ETH))
    print("target effective balance: %d ETH" % v.effective_balance_eth)
    print("active validators: %d" % len(state.active_validators()))
    print("total effective balance: %d ETH"
          % state.total_effective_balance_eth())
    print("sweep:", [(pk, w // GWEI_PER_ETH)
                     for pk, w in state.sweep_excess_balances()])


if __name__ == "__main__":
    if "--test" in sys.argv:
        import doctest
        failures, _ = doctest.testmod(verbose=False)
        raise SystemExit(1 if failures else 0)
    demo()
