# IRON AI – owner-attributed Ethereum inventory (read only)

This optional local tool complements Dora; it is not a wallet, custody service, or proof of ownership.
Dora is an Ethereum Beacon Chain explorer. The public fork contains examples, not a private balance database.

Run with Python 3.10+ (standard library only):

    python3 -m unittest discover -s tools/iron_portfolio -v
    python3 tools/iron_portfolio/portfolio.py /private/path/portfolio.json

Keep your private configuration and output **outside the repository**. Never add seed phrases,
private keys, API keys, login links, addresses associated with your identity, or account exports
to this public fork. Connect only trusted Ethereum mainnet nodes and a synchronized Dora instance
you control or are authorized to query. Use HTTPS for remote services; queries reveal public addresses
to the chosen providers. No transaction, approval, transfer, or signing method exists in this tool.

Private configuration schema:
- `execution_rpc`, `beacon_api`, `dora_url`: trusted service base URLs (no credentials or query strings).
- `addresses`: list of objects with `address` (public 0x Ethereum address) and `evidence` (local reference to an ownership record). This is user attribution, not cryptographic proof.
- `erc20_contracts`: list of explicitly selected public ERC-20 contract addresses. Every listed wallet is queried for each token.
- `usd_quotes`: optional object keyed by `ETH` or lowercase ERC-20 contract address; each value has `usd` (decimal string), `as_of` (ISO 8601 timezone-aware timestamp), `source` (price evidence). Quotes older than 24 hours are not included.

Start from `example.json` (no addresses). No entries yields an unknown total and performs no network queries.

The tool uses a single finalized Beacon block plus matching execution block hash to query
ETH and ERC-20 balances and the current balance of native validators discovered using Dora's
withdrawal-address API. It cross-checks validator public key and withdrawal credentials against
the Beacon state. It counts each validator once. It does not sum prior deposits, rewards,
withdrawals or historical mining payouts into current balances. It uses decimal arithmetic and
refuses a failed or inconsistent query rather than inventing a zero balance. The priced subtotal
is for listed assets with user-supplied fresh quotes; it is not a complete portfolio valuation.
Dora discovery depends on the completeness of the configured index; a missing validator is not
proof of absence. Run only against a synced mainnet deployment and compare coverage to your own records.

Ethereum mainnet stopped proof-of-work mining at the Merge. Other mining pools, storage services,
custodial platforms, other chains, NFTs, DeFi positions and liquid/pooled staking require separate
authenticated statements or protocol-specific read-only evidence. Contract administration,
transaction senders, explorer names, and public test data alone do not establish ownership.

Reference: https://ethereum.org/developers/docs/apis/json-rpc/
and https://ethereum.org/roadmap/merge/ .
