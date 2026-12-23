#!/usr/bin/env python3
"""Read-only Ethereum mainnet inventory. Private inputs and outputs stay local."""
import argparse
import datetime as dt
import json
import re
import sys
from decimal import Decimal, localcontext
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}\Z")
HASH = re.compile(r"0x[0-9a-fA-F]{64}\Z")
MAX_RESPONSE = 32 * 1024 * 1024
UTC = dt.timezone.utc
METHODS = {"eth_chainId", "eth_getBlockByHash", "eth_getBalance", "eth_call"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Redirects are not allowed")


def endpoint(url):
    p = urlsplit(url)
    if (p.scheme not in ("http", "https") or not p.hostname or
            p.username or p.password or p.query or p.fragment or
            (p.scheme == "http" and p.hostname not in ("localhost", "127.0.0.1", "::1"))):
        raise ValueError("Use a trusted HTTPS endpoint or a local HTTP node, without credentials in URL")
    return url.rstrip("/")


def request(url, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=body, headers={"Accept": "application/json", "Content-Type": "application/json"})
    with build_opener(NoRedirect()).open(req, timeout=20) as response:
        raw = response.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError("Response too large")
    return json.loads(raw)


def rpc(base, method, params):
    if method not in METHODS:
        raise ValueError("Only inventory RPC methods are allowed")
    response = request(base, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    if response.get("id") != 1 or "error" in response or response.get("result") is None:
        raise ValueError("RPC query failed")
    return response["result"]


def addr(value):
    if not isinstance(value, str) or not ADDRESS.fullmatch(value):
        raise ValueError("Expected a public Ethereum address")
    return value.lower()


def uint(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]+", value):
        raise ValueError("Invalid RPC quantity")
    number = int(value, 16)
    if number >= 2**256:
        raise ValueError("Invalid uint256")
    return number


def decimal_amount(raw, digits):
    if not 0 <= digits <= 255:
        raise ValueError("Invalid token decimals")
    with localcontext() as context:
        context.prec = 360
        return Decimal(raw).scaleb(-digits)


def checked_decimal(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,90}(?:\.[0-9]{1,90})?", value):
        raise ValueError("Use a nonnegative decimal string")
    return Decimal(value)


def timestamp(value):
    t = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("Timestamp must include timezone")
    return t


def add_price(row, quotes, now):
    quote = quotes.get(row["asset"])
    row["usd"] = None
    if quote is None:
        return
    t = timestamp(quote["as_of"])
    if not quote.get("source") or not dt.timedelta(0) <= now - t <= dt.timedelta(hours=24):
        return
    with localcontext() as context:
        context.prec = 600
        row["usd"] = str(Decimal(row["quantity"]) * checked_decimal(quote["usd"]))
    row["quote_source"] = quote["source"]
    row["quote_as_of"] = quote["as_of"]


def snapshot(execution, beacon):
    if uint(rpc(execution, "eth_chainId", [])) != 1:
        raise ValueError("Execution endpoint is not Ethereum mainnet")
    if str(request(beacon + "/eth/v1/config/deposit_contract")["data"]["chain_id"]) != "1":
        raise ValueError("Beacon endpoint is not Ethereum mainnet")
    h = request(beacon + "/eth/v1/beacon/headers/finalized")["data"]
    root = h["root"]
    if not HASH.fullmatch(root):
        raise ValueError("Invalid beacon block root")
    message = h["header"]["message"]
    block = request(beacon + "/eth/v2/beacon/blocks/" + root)["data"]["message"]
    if block["state_root"] != message["state_root"] or block["slot"] != message["slot"]:
        raise ValueError("Beacon snapshot mismatch")
    state = message["state_root"]
    payload = block["body"]["execution_payload"]
    block_hash = payload["block_hash"]
    if not HASH.fullmatch(state) or not HASH.fullmatch(block_hash):
        raise ValueError("Invalid snapshot root")
    el = rpc(execution, "eth_getBlockByHash", [block_hash, False])
    if el["hash"].lower() != block_hash.lower() or uint(el["number"]) != int(payload["block_number"]):
        raise ValueError("Execution and beacon snapshots do not match")
    return state, block_hash, el["number"], message["slot"]


def discover(dora, address):
    """Dora provides candidate indices, not proof of wallet ownership."""
    seen = {}
    limit = 200
    for offset in range(0, 20000, limit):
        obj = request(dora + "/api/v1/validator/withdrawalCredentials/" + address +
                      "?limit=" + str(limit) + "&offset=" + str(offset))
        if obj.get("status") != "OK" or not isinstance(obj.get("data"), list):
            raise ValueError("Dora discovery failed")
        rows = obj["data"]
        if len(rows) > limit:
            raise ValueError("Unexpected Dora page size")
        for row in rows:
            index = int(row["validatorindex"])
            pk = row["publickey"].lower()
            if index < 0 or not re.fullmatch(r"0x[0-9a-f]{96}", pk) or index in seen:
                raise ValueError("Duplicate or invalid Dora result")
            seen[index] = pk
        if len(rows) < limit:
            return seen
    raise ValueError("Dora discovery page limit reached; result incomplete")


def check_validator(beacon, state, index, pk, address):
    v = request(beacon + "/eth/v1/beacon/states/" + state + "/validators/" + str(index))["data"]
    cred = v["validator"]["withdrawal_credentials"].lower()
    if (int(v["index"]) != index or v["validator"]["pubkey"].lower() != pk or
            cred not in ("0x01" + "00" * 11 + address[2:], "0x02" + "00" * 11 + address[2:])):
        raise ValueError("Validator withdrawal credential does not match the listed address")
    balance = int(v["balance"])
    if not 0 <= balance < 2**64:
        raise ValueError("Invalid validator balance")
    return decimal_amount(balance, 9)


def inventory(config, now=None):
    now = now or dt.datetime.now(UTC)
    addresses = {}
    for item in config.get("addresses", []):
        address = addr(item["address"])
        if address in addresses or not isinstance(item.get("evidence"), str) or not item["evidence"].strip():
            raise ValueError("Each unique address must have a local ownership-evidence reference")
        addresses[address] = item["evidence"]
    if not addresses:
        return {"status": "no_ownership_input", "rows": [], "priced_subtotal_usd": None,
                "complete_portfolio_total_usd": None, "note": "No owner-attributed public addresses supplied."}
    tokens = []
    for token in config.get("erc20_contracts", []):
        contract = addr(token)
        if contract in tokens:
            raise ValueError("Duplicate ERC-20 contract")
        tokens.append(contract)
    execution, beacon, dora = map(endpoint, [config[k] for k in ("execution_rpc", "beacon_api", "dora_url")])
    state, block_hash, block_number, slot = snapshot(execution, beacon)
    block_ref = {"blockHash": block_hash, "requireCanonical": True}
    rows = []
    indices = set()
    for address, evidence in addresses.items():
        def row(category, asset, amount, **extra):
            record = {"category": category, "asset": asset, "quantity": str(amount),
                      "address": address, "ownership": "user_attributed_not_independently_verified",
                      "evidence": evidence, **extra}
            add_price(record, config.get("usd_quotes", {}), now)
            rows.append(record)
        row("liquid", "ETH", decimal_amount(uint(rpc(execution, "eth_getBalance", [address, block_ref])), 18))
        for contract in tokens:
            decimals = uint(rpc(execution, "eth_call", [{"to": contract, "data": "0x313ce567"}, block_ref]))
            amount = uint(rpc(execution, "eth_call", [{"to": contract, "data": "0x70a08231" + "00"*12 + address[2:]}, block_ref]))
            row("erc20", contract, decimal_amount(amount, decimals))
        for index, pk in discover(dora, address).items():
            if index in indices:
                raise ValueError("Duplicate validator across addresses")
            indices.add(index)
            row("native_staking", "ETH", check_validator(beacon, state, index, pk, address), validator_index=index)
    with localcontext() as context:
        context.prec = 650
        priced = [Decimal(r["usd"]) for r in rows if r["usd"] is not None]
        subtotal = str(sum(priced, Decimal(0))) if priced else None
    return {"status": "partial_inventory", "network": "ethereum-mainnet", "as_of": now.isoformat(),
            "execution_block": block_number, "execution_block_hash": block_hash,
            "beacon_state_root": state, "beacon_slot": slot, "rows": rows,
            "priced_subtotal_usd": subtotal, "unpriced_rows": sum(r["usd"] is None for r in rows),
            "complete_portfolio_total_usd": None,
            "not_covered": ["Unlisted tokens", "NFTs", "DeFi and pooled staking", "custodial accounts",
                            "historical mining and other-chain mining", "storage positions", "other networks"],
            "note": "Current balances only. Historical deposits, withdrawals and rewards are not added again. "
                    "Dora discovery depends on the configured explorer index. Addresses are owner-attributed, not proof of control."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", help="Private local JSON configuration (do not commit)")
    args = parser.parse_args()
    try:
        with open(args.config, encoding="utf-8") as f:
            result = inventory(json.load(f))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except Exception:
        # Do not echo private endpoints, addresses, response payloads or local evidence on failure.
        print(json.dumps({"status":"query_failed", "complete_portfolio_total_usd":None,
                          "note":"Check endpoints, network, configuration and Dora pagination locally."}))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
