import pytest
from decimal import Decimal
from handler import execute_action, handle_webhook

def test_calculate_bundle_fiscal_split_invariants():
    """Test fiscal split logic with standard bundle payload."""
    payload = {
        "total_price": "100.00",
        "items": [
            {"sku": "A", "price": "33.33"},
            {"sku": "B", "price": "33.33"},
            {"sku": "C", "price": "33.34"}
        ]
    }
    result = execute_action("calculate_bundle_fiscal_split", payload, {})
    
    assert result["status"] == "success"
    splits = result["split"]
    assert len(splits) == 3
    assert sum(s["fiscal_price"] for s in splits) == Decimal("100.00")
    assert splits[0]["sku"] == "A"
    assert splits[0]["fiscal_price"] == Decimal("33.33")

def test_validate_wholesale_margin_floor_edge_cases():
    """Test margin floor validation with B2B edge cases."""
    # Case: Margin exactly at floor
    res1 = execute_action("validate_wholesale_margin_floor", {
        "cost": 80, "price": 100, "min_allowed_margin_pct": 20
    }, {})
    assert res1["is_valid"] is True
    assert res1["margin"] == 0.2000

    # Case: Margin below floor
    res2 = execute_action("validate_wholesale_margin_floor", {
        "cost": 90, "price": 100, "min_allowed_margin_pct": 15
    }, {})
    assert res2["is_valid"] is False
    assert res2["margin"] == 0.1000

    # Case: Zero price (division by zero protection)
    res3 = execute_action("validate_wholesale_margin_floor", {
        "cost": 10, "price": 0, "min_allowed_margin_pct": 10
    }, {})
    assert res3["is_valid"] is False
    assert res3["margin"] == 0.0

def test_sync_tax_adjusted_price_auth_states():
    """Test sync action with and without authentication."""
    # No token
    res_offline = execute_action("sync_tax_adjusted_price", {}, {})
    assert res_offline["status"] == "offline_mode"
    
    # With token
    res_online = execute_action("sync_tax_adjusted_price", {}, {"access_token": "secret_123"})
    assert res_online["status"] == "synced"
    assert "timestamp" in res_online

def test_handle_webhook_integration():
    """Test webhook classification and processing."""
    payload = {
        "total": "200.00",
        "items": [{"sku": "ITEM-1", "price": "200.00"}]
    }
    result = handle_webhook("order.created", payload, {})
    
    assert result["handled"] is True
    assert result["event_type"] == "order.created"
    assert "fiscal_audit" in result
    assert result["fiscal_audit"]["split"][0]["fiscal_price"] == Decimal("200.00")

    # Test unhandled event
    unhandled = handle_webhook("order.deleted", {}, {})
    assert unhandled["handled"] is False

def test_boundary_resilience():
    """Test resilience against empty or invalid inputs."""
    # Empty items list
    res = execute_action("calculate_bundle_fiscal_split", {"total_price": 100, "items": []}, {})
    assert res["split"] == []

    # Unknown action
    with pytest.raises(ValueError, match="Unknown action"):
        execute_action("invalid_action", {}, {})

    # Malformed numeric strings
    with pytest.raises(Exception):
        execute_action("calculate_bundle_fiscal_split", {"total_price": "abc", "items": []}, {})

def test_fiscal_split_rounding_residual():
    """Verify that the last item absorbs rounding residuals."""
    payload = {
        "total_price": "10.00",
        "items": [
            {"sku": "1", "price": "3.333"},
            {"sku": "2", "price": "3.333"},
            {"sku": "3", "price": "3.334"}
        ]
    }
    result = execute_action("calculate_bundle_fiscal_split", payload, {})
    # 3.33 + 3.33 + 3.34 = 10.00
    assert result["split"][0]["fiscal_price"] == Decimal("3.33")
    assert result["split"][1]["fiscal_price"] == Decimal("3.33")
    assert result["split"][2]["fiscal_price"] == Decimal("3.34")