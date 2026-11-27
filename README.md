# eip7251-max-effective-balance

EIP-7251: increase the maximum effective balance (Pectra) simulator in pure Python. No dependencies.

Before Electra every validator's effective balance was capped at 32 ETH, no matter how much it held. EIP-7251 lets validators with compounding withdrawal credentials (`0x02`) hold an effective balance of up to **2048 ETH**, so large stakers can consolidate many 32 ETH validators into one.

## What it models

- **Effective balance** — balance rounded down to whole ETH, capped at 32 ETH for classic (`0x01`) credentials and at 2048 ETH for compounding (`0x02`) credentials.
- **Compounding credentials** — `switch_to_compounding()` opts a validator into `0x02` credentials; its effective balance can jump from 32 ETH to its full balance (up to 2048 ETH).
- **Consolidation** — `request_consolidation(source, target)` + `process_consolidations(epoch)` moves a source validator's whole balance into a compounding target and exits the source (validated: distinct, both active, target compounding).
- **Partial-withdrawal sweeps** — `sweep_excess_balances()` skims any balance above a validator's own cap, up to 16 withdrawals per block (`MAX_WITHDRAWALS_PER_PAYLOAD`).
- **Activation churn limit** — `activation_churn_limit(n)` (Electra raised the floor to 8 per epoch).

## Usage

```python
from max_eb import BeaconState, GWEI_PER_ETH

state = BeaconState()
target = state.add_validator("0xtarget", 32, compounding=True)
src = state.add_validator("0xsrc", 32)
state.request_consolidation(src, target)
state.process_consolidations(epoch=100)

v = state.validators[target]
print(v.balance // GWEI_PER_ETH)            # 64
print(v.effective_balance_eth)              # 64
print(state.sweep_excess_balances())        # [] — nothing above the 2048 ETH cap
```

Run the demo:

```bash
python3 max_eb.py
```

Run the tests (57 doctests):

```bash
python3 max_eb.py --test
```

## Constants (gwei)

| Constant | Value |
| --- | --- |
| `MIN_ACTIVATION_BALANCE` | 32 ETH |
| `MAX_EFFECTIVE_BALANCE` (pre-Electra) | 32 ETH |
| `MAX_EFFECTIVE_BALANCE_ELECTRA` | 2048 ETH |
| `EFFECTIVE_BALANCE_INCREMENT` | 1 ETH |
| `MAX_WITHDRAWALS_PER_PAYLOAD` | 16 |
| `MAX_PER_EPOCH_ACTIVATION_CHURN_LIMIT` | 8 |
