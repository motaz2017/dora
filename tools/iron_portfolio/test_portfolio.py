import datetime as dt
import unittest
from unittest.mock import patch
import portfolio as p

A = "0x" + "1"*40
T = "0x" + "2"*40
PK = "0x" + "3"*96
STATE = "0x" + "4"*64
BLOCK = "0x" + "5"*64
NOW = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)

class PortfolioTest(unittest.TestCase):
    def test_empty_never_queries_or_returns_zero(self):
        with patch.object(p, "request") as call:
            r = p.inventory({})
            call.assert_not_called()
        self.assertIsNone(r["complete_portfolio_total_usd"])
        self.assertIsNone(r["priced_subtotal_usd"])

    def test_invalid_duplicate_or_missing_evidence(self):
        for rows in [[{"address": A}], [{"address": "bad", "evidence":"x"}],
                     [{"address": A, "evidence":"x"}, {"address": A, "evidence":"y"}]]:
            with self.assertRaises(ValueError):
                p.inventory({"addresses":rows})

    def test_rejects_remote_http_and_credentials(self):
        for url in ("http://example.org", "https://name:pass@example.org", "https://example.org?q=1"):
            with self.assertRaises(ValueError):
                p.endpoint(url)

    def test_rpc_transaction_not_allowed(self):
        with patch.object(p, "request") as call:
            with self.assertRaises(ValueError):
                p.rpc("https://example.org", "eth_sendRawTransaction", [])
            call.assert_not_called()

    def test_snapshot_rejects_wrong_chain(self):
        with patch.object(p, "rpc", return_value="0x5"):
            with self.assertRaisesRegex(ValueError, "not Ethereum mainnet"):
                p.snapshot("http://localhost", "http://localhost")

    def test_dora_pagination(self):
        page = [{"validatorindex":i,"publickey":PK} for i in range(200)]
        with patch.object(p, "request", side_effect=[{"status":"OK","data":page},
                                                    {"status":"OK","data":[{"validatorindex":200,"publickey":PK}]}]):
            self.assertEqual(len(p.discover("http://localhost", A)), 201)
        with patch.object(p, "request", side_effect=[{"status":"OK","data":page},{"status":"OK","data":page}]):
            with self.assertRaises(ValueError):
                p.discover("http://localhost", A)

    def test_wrong_withdrawal_address(self):
        with patch.object(p,"request",return_value={"data":{"index":"1","balance":"32000000000",
              "validator":{"pubkey":PK,"withdrawal_credentials":"0x01"+"00"*11+"2"*40}}}):
            with self.assertRaises(ValueError):
                p.check_validator("http://localhost", STATE, 1, PK, A)

    def test_stale_price_missing_not_zero(self):
        row = {"asset":"ETH","quantity":"1"}
        p.add_price(row, {"ETH":{"usd":"1000","as_of":"2025-12-01T00:00:00+00:00","source":"mock"}}, NOW)
        self.assertIsNone(row["usd"])

    def test_inventory_mock_no_double_count_and_exact_decimals(self):
        config = {"addresses":[{"address":A,"evidence":"mock"}], "erc20_contracts":[T],
                  "execution_rpc":"http://localhost","beacon_api":"http://localhost","dora_url":"http://localhost",
                  "usd_quotes":{"ETH":{"usd":"1000","as_of":NOW.isoformat(),"source":"mock"}}}
        with patch.object(p, "snapshot", return_value=(STATE,BLOCK,"0x123","456")), \
             patch.object(p,"rpc",side_effect=[hex(10**18),hex(6),hex(1234567)]) as rpc, \
             patch.object(p,"discover",return_value={1:PK}), \
             patch.object(p,"check_validator",return_value=p.Decimal("32.5")):
            r = p.inventory(config,NOW)
        self.assertEqual(p.Decimal(r["priced_subtotal_usd"]),p.Decimal("33500"))
        self.assertEqual(r["rows"][1]["quantity"],"1.234567")
        self.assertEqual(r["unpriced_rows"],1)
        self.assertIsNone(r["complete_portfolio_total_usd"])
        self.assertEqual(rpc.call_args_list[0].args[2][1]["blockHash"],BLOCK)

if __name__ == "__main__":
    unittest.main()
