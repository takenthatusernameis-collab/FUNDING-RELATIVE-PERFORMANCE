from decimal import Decimal as D
import pytest
from funding_relative_performance.portfolio import funding_cashflow
from scripts.funding_paper_cycle import select_extremes

def instrument(i, symbol):
    return {"instrument_id": i, "symbol": symbol, "usdt_account_eligible": True,
            "contract_size": "1", "quantity_step_contracts": "1",
            "min_contracts": "1", "max_contracts": "100000",
            "taker_fee_rate": "0.001", "max_leverage": 20}

def ticker(symbol, rate):
    import time
    stamp = int(time.time() * 1000)
    return {"symbol": symbol, "funding_rate": str(rate), "mark_price": "10",
            "timestamp_ms": stamp, "next_funding_timestamp_ms": stamp + 28_800_000}

def test_direct_inverse_selection():
    rows = [instrument(1,"A"), instrument(2,"B"), instrument(3,"C")]
    result = select_extremes(rows, [ticker("A","0.001"),ticker("B","-0.002"),ticker("C","0.0005")])
    assert result["highest_positive"]["instrument"]["symbol"] == "A"
    assert result["most_negative"]["instrument"]["symbol"] == "B"

def test_most_negative_is_minimum_signed_rate():
    rows = [instrument(1,"A"),instrument(2,"B"),instrument(3,"C")]
    result = select_extremes(rows,[ticker("A","-0.0001"),ticker("B","-0.003"),ticker("C","0.001")])
    assert result["most_negative"]["rate"] == D("-0.003")

def test_ties_use_lexical_symbol():
    rows = [instrument(1,"A"),instrument(2,"Z"),instrument(3,"N")]
    result = select_extremes(rows,[ticker("A","0.01"),ticker("Z","0.01"),ticker("N","-0.01")])
    assert result["highest_positive"]["instrument"]["symbol"] == "A"

def test_missing_sign_fails_closed():
    with pytest.raises(RuntimeError):
        select_extremes([instrument(1,"A")],[ticker("A","0.001")])

def test_funding_transfer_signs():
    q, mark = D("10"), D("100")
    assert funding_cashflow("long",q,mark,D("0.001")) == D("-1")
    assert funding_cashflow("short",q,mark,D("0.001")) == D("1")
    assert funding_cashflow("long",q,mark,D("-0.001")) == D("1")
    assert funding_cashflow("short",q,mark,D("-0.001")) == D("-1")

def test_account_direction_configuration_is_mirrored():
    from scripts.funding_paper_cycle import ACCOUNTS
    assert ACCOUNTS["direct"]["long"] == "highest_positive"
    assert ACCOUNTS["direct"]["short"] == "most_negative"
    assert ACCOUNTS["inverse"]["long"] == "most_negative"
    assert ACCOUNTS["inverse"]["short"] == "highest_positive"
