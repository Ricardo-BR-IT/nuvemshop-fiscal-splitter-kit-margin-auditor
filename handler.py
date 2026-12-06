import json
import hmac
import hashlib
import re
from decimal import Decimal, ROUND_HALF_UP, ROUND_DOWN
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

def _validate_cnpj(cnpj: str) -> bool:
    """Validates Brazilian CNPJ using Modulo-11 algorithm."""
    cnpj = re.sub(r'\D', '', cnpj)
    if len(cnpj) != 14: return False
    def calc_digit(digits: str, weights: List[int]) -> int:
        s = sum(int(d) * w for d, w in zip(digits, weights))
        return 0 if s % 11 < 2 else 11 - (s % 11)
    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    w2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = calc_digit(cnpj[:12], w1)
    d2 = calc_digit(cnpj[:12] + str(d1), w2)
    return cnpj[-2:] == f"{d1}{d2}"

def _calculate_fiscal_split(total_price: Decimal, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Pro-rata fiscal distribution with residual adjustment to ensure sum matches total."""
    total_item_sum = sum(Decimal(str(i['price'])) for i in items)
    if total_item_sum == 0: return []
    
    results = []
    running_total = Decimal('0.00')
    for idx, i in enumerate(items):
        price = Decimal(str(i['price']))
        if idx == len(items) - 1:
            fiscal_price = total_price - running_total
        else:
            fiscal_price = (price / total_item_sum * total_price).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        
        running_total += fiscal_price
        results.append({
            "sku": i['sku'],
            "fiscal_price": fiscal_price,
            "tax_basis": i.get('tax_rate', 0.0)
        })
    return results

def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """Core domain logic for fiscal splitting and margin auditing."""
    if action == "calculate_bundle_fiscal_split":
        items = payload.get("items", [])
        total = Decimal(str(payload.get("total_price", 0)))
        return {"status": "success", "split": _calculate_fiscal_split(total, items)}

    elif action == "validate_wholesale_margin_floor":
        cost = Decimal(str(payload.get("cost", 0)))
        price = Decimal(str(payload.get("price", 0)))
        min_margin = Decimal(str(payload.get("min_allowed_margin_pct", 0))) / 100
        current_margin = (price - cost) / price if price > 0 else Decimal('0')
        is_valid = current_margin >= min_margin
        return {
            "is_valid": bool(is_valid), 
            "margin": float(current_margin.quantize(Decimal('0.0001'))), 
            "floor": float(min_margin)
        }

    elif action == "sync_tax_adjusted_price":
        token = tenant_ctx.get("access_token")
        if not token:
            return {"status": "offline_mode", "message": "No API token provided for sync"}
        return {"status": "synced", "timestamp": datetime.now(timezone.utc).isoformat()}

    raise ValueError(f"Unknown action: {action}")

def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """Classifies and processes Nuvemshop webhooks."""
    handled_events = ["order.created", "order.paid", "invoice.payment_failed"]
    if event_type not in handled_events:
        return {"handled": False, "event_type": event_type}
    
    result = {"handled": True, "event_type": event_type, "processed_at": datetime.now(timezone.utc).isoformat()}
    
    if event_type == "order.created":
        result["fiscal_audit"] = execute_action("calculate_bundle_fiscal_split", {
            "total_price": payload.get("total", 0),
            "items": payload.get("items", [])
        }, tenant_ctx)
        
    return result

def verify_nuvemshop_signature(payload_str: str, signature: str, secret: str) -> bool:
    """Verifies HMAC-SHA256 signature for incoming webhooks."""
    expected = hmac.new(secret.encode(), payload_str.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)