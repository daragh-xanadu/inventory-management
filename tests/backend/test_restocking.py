"""
Tests for restocking API endpoints (recommendations and restocking orders).
"""
import pytest

import main


@pytest.fixture(autouse=True)
def reset_restocking_orders():
    """Submitted orders are module-level state, so clear them around every test."""
    main.restocking_orders.clear()
    yield
    main.restocking_orders.clear()


def _gap(forecast):
    return forecast["forecasted_demand"] - forecast["current_demand"]


def _full_cost(client):
    """Cost of restocking every forecast item's positive growth gap."""
    forecasts = client.get("/api/demand").json()
    return sum(_gap(f) * f["unit_cost"] for f in forecasts if _gap(f) > 0)


class TestRestockRecommendations:
    """Test suite for GET /api/restocking/recommendations."""

    def test_recommendations_structure(self, client):
        """Test the response contains the summary fields and typed items."""
        response = client.get("/api/restocking/recommendations?budget=1000")
        assert response.status_code == 200

        data = response.json()
        for field in ["budget", "total_cost", "remaining", "max_useful_budget", "items"]:
            assert field in data
        assert isinstance(data["items"], list)
        assert len(data["items"]) > 0

        for item in data["items"]:
            for field in ["sku", "name", "trend", "unit_cost", "quantity", "line_total", "lead_time_days"]:
                assert field in item
            assert isinstance(item["quantity"], int)
            assert item["quantity"] > 0
            assert abs(item["line_total"] - item["quantity"] * item["unit_cost"]) < 0.01

    def test_zero_budget_returns_no_items(self, client):
        """Test that a zero budget recommends nothing."""
        data = client.get("/api/restocking/recommendations?budget=0").json()
        assert data["items"] == []
        assert data["total_cost"] == 0

    def test_negative_budget_rejected(self, client):
        """Test that a negative budget returns 400."""
        response = client.get("/api/restocking/recommendations?budget=-5")
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_non_finite_budget_rejected(self, client):
        """Test that NaN and infinite budgets return 400 rather than a server error."""
        for value in ["nan", "inf", "-inf"]:
            response = client.get(f"/api/restocking/recommendations?budget={value}")
            assert response.status_code == 400

    def test_total_cost_within_budget(self, client):
        """Test that recommendations never exceed the budget at several levels."""
        for budget in [50, 500, 1234.56, 3000]:
            data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
            assert data["total_cost"] <= budget + 0.01
            assert abs(data["remaining"] - (budget - data["total_cost"])) < 0.01
            calculated = sum(i["line_total"] for i in data["items"])
            assert abs(data["total_cost"] - calculated) < 0.01

    def test_max_useful_budget_calculation(self, client):
        """Test max_useful_budget equals the cost of every positive growth gap."""
        data = client.get("/api/restocking/recommendations?budget=0").json()
        assert abs(data["max_useful_budget"] - _full_cost(client)) < 0.01

    def test_full_budget_covers_every_gap(self, client):
        """Test that the max useful budget restocks each positive gap in full."""
        forecasts = client.get("/api/demand").json()
        expected = {f["item_sku"]: _gap(f) for f in forecasts if _gap(f) > 0}

        budget = _full_cost(client) + 1
        data = client.get(f"/api/restocking/recommendations?budget={budget}").json()
        recommended = {i["sku"]: i["quantity"] for i in data["items"]}
        assert recommended == expected

    def test_decreasing_items_never_recommended(self, client):
        """Test that items with falling demand are never recommended."""
        data = client.get("/api/restocking/recommendations?budget=1000000").json()
        for item in data["items"]:
            assert item["trend"].lower() != "decreasing"

    def test_increasing_items_ranked_first(self, client):
        """Test increasing-trend items come before stable ones."""
        data = client.get("/api/restocking/recommendations?budget=1000000").json()
        trends = [i["trend"].lower() for i in data["items"]]
        assert "increasing" in trends
        first_non_increasing = next((n for n, t in enumerate(trends) if t != "increasing"), len(trends))
        assert all(t != "increasing" for t in trends[first_non_increasing:])

    def test_partial_fill_when_budget_runs_out(self, client):
        """Test the first item that does not fit is partially filled and the list stops."""
        full = client.get("/api/restocking/recommendations?budget=1000000").json()["items"]
        first = full[0]
        # Enough for the first item's full gap plus part of the second.
        budget = first["line_total"] + full[1]["unit_cost"] * 2.5
        data = client.get(f"/api/restocking/recommendations?budget={budget}").json()

        assert len(data["items"]) == 2
        assert data["items"][0]["quantity"] == first["quantity"]
        assert data["items"][1]["sku"] == full[1]["sku"]
        assert data["items"][1]["quantity"] == 2


class TestRestockingOrders:
    """Test suite for the restocking orders endpoints."""

    def test_get_restocking_orders_empty(self, client):
        """Test the list starts empty."""
        response = client.get("/api/restocking-orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_restocking_order(self, client):
        """Test creating an order prices it on the server and uses the longest lead time."""
        forecasts = {f["item_sku"]: f for f in client.get("/api/demand").json()}
        payload = {"items": [
            {"item_sku": "WDG-001", "quantity": 10},
            {"item_sku": "CTL-330", "quantity": 2},
        ]}
        response = client.post("/api/restocking-orders", json=payload)
        assert response.status_code == 201

        order = response.json()
        assert order["status"] == "Submitted"
        assert order["order_number"].startswith("RST-")
        expected_total = 10 * forecasts["WDG-001"]["unit_cost"] + 2 * forecasts["CTL-330"]["unit_cost"]
        assert abs(order["total_value"] - expected_total) < 0.01
        assert order["lead_time_days"] == max(
            forecasts["WDG-001"]["lead_time_days"], forecasts["CTL-330"]["lead_time_days"]
        )
        assert "T" in order["order_date"]
        assert "T" in order["expected_delivery"]
        assert order["expected_delivery"] > order["order_date"]

    def test_created_order_appears_in_list_newest_first(self, client):
        """Test submitted orders are listed, newest first."""
        client.post("/api/restocking-orders", json={"items": [{"item_sku": "WDG-001", "quantity": 1}]})
        second = client.post("/api/restocking-orders", json={"items": [{"item_sku": "GSK-203", "quantity": 1}]}).json()

        data = client.get("/api/restocking-orders").json()
        assert len(data) == 2
        assert data[0]["id"] == second["id"]

    def test_create_order_unknown_sku(self, client):
        """Test an unknown SKU returns 400."""
        response = client.post("/api/restocking-orders", json={"items": [{"item_sku": "NOPE-999", "quantity": 1}]})
        assert response.status_code == 400
        assert "unknown sku" in response.json()["detail"].lower()

    def test_create_order_empty_items(self, client):
        """Test an order with no items returns 400."""
        response = client.post("/api/restocking-orders", json={"items": []})
        assert response.status_code == 400

    def test_create_order_zero_quantity(self, client):
        """Test a zero quantity returns 400."""
        response = client.post("/api/restocking-orders", json={"items": [{"item_sku": "WDG-001", "quantity": 0}]})
        assert response.status_code == 400

    def test_create_order_duplicate_sku(self, client):
        """Test the same SKU twice in one order returns 400."""
        payload = {"items": [
            {"item_sku": "WDG-001", "quantity": 1},
            {"item_sku": "WDG-001", "quantity": 2},
        ]}
        response = client.post("/api/restocking-orders", json=payload)
        assert response.status_code == 400
        assert "duplicate" in response.json()["detail"].lower()

    def test_failed_order_not_stored(self, client):
        """Test a rejected order is not added to the list."""
        client.post("/api/restocking-orders", json={"items": [{"item_sku": "NOPE-999", "quantity": 1}]})
        assert client.get("/api/restocking-orders").json() == []
