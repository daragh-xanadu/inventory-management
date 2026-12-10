"""
Tests for the purchase order and task API endpoints.
"""
import pytest

import main


@pytest.fixture(autouse=True)
def reset_in_memory_state():
    """Both stores live in memory, so clear them around each test to keep tests independent."""
    saved_pos = list(main.purchase_orders)
    saved_tasks = list(main.tasks)
    saved_next_task = main._next_task_number
    saved_next_po = main._next_po_number
    main.purchase_orders.clear()
    main.tasks.clear()
    main._next_task_number = 1
    main._next_po_number = 1
    yield
    main.purchase_orders[:] = saved_pos
    main.tasks[:] = saved_tasks
    main._next_task_number = saved_next_task
    main._next_po_number = saved_next_po


@pytest.fixture
def po_payload():
    """Valid purchase order request for the first backlog item."""
    return {
        "backlog_item_id": "1",
        "supplier_name": "Acme Filters",
        "quantity": 350,
        "unit_cost": 8.4,
        "expected_delivery_date": "2026-12-20",
        "notes": "Expedite",
    }


class TestPurchaseOrderEndpoints:
    """Test suite for purchase order endpoints."""

    def test_get_purchase_orders_empty(self, client):
        """Test listing purchase orders when none exist."""
        response = client.get("/api/purchase-orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_purchase_order(self, client, po_payload):
        """Test creating a purchase order returns the stored PO."""
        response = client.post("/api/purchase-orders", json=po_payload)
        assert response.status_code == 201

        po = response.json()
        assert po["id"] == "PO-0001"
        assert po["backlog_item_id"] == "1"
        assert po["supplier_name"] == "Acme Filters"
        assert po["quantity"] == 350
        assert abs(po["unit_cost"] - 8.4) < 0.01
        assert po["expected_delivery_date"] == "2026-12-20"
        assert po["status"] == "pending"
        assert len(po["created_date"]) == 10  # YYYY-MM-DD
        assert po["notes"] == "Expedite"

    def test_created_purchase_order_is_listed(self, client, po_payload):
        """Test a created PO appears in the purchase order list."""
        created = client.post("/api/purchase-orders", json=po_payload).json()

        response = client.get("/api/purchase-orders")
        assert response.status_code == 200
        assert response.json() == [created]

    def test_backlog_includes_purchase_order(self, client, po_payload):
        """Test the backlog item carries its PO so 'View PO' survives a reload."""
        created = client.post("/api/purchase-orders", json=po_payload).json()

        backlog = client.get("/api/backlog").json()
        item = next(b for b in backlog if b["id"] == "1")
        assert item["has_purchase_order"] is True
        assert item["purchase_order_id"] == created["id"]
        assert item["purchase_order"] == created

        # Items without a PO stay unflagged
        for other in (b for b in backlog if b["id"] != "1"):
            assert other["has_purchase_order"] is False
            assert other["purchase_order_id"] is None
            assert other["purchase_order"] is None

    def test_create_purchase_order_unknown_backlog_item(self, client, po_payload):
        """Test raising a PO for a backlog item that doesn't exist."""
        po_payload["backlog_item_id"] = "nonexistent-999"
        response = client.post("/api/purchase-orders", json=po_payload)
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_create_duplicate_purchase_order(self, client, po_payload):
        """Test a backlog item can only have one purchase order."""
        assert client.post("/api/purchase-orders", json=po_payload).status_code == 201

        response = client.post("/api/purchase-orders", json=po_payload)
        assert response.status_code == 409
        # User-facing message names the SKU of backlog item "1", not its internal id
        assert response.json()["detail"] == "FLT-405 already has a purchase order"
        assert len(client.get("/api/purchase-orders").json()) == 1

    @pytest.mark.parametrize("field,value", [
        ("quantity", 0),
        ("quantity", -5),
        ("unit_cost", -1),
        ("supplier_name", ""),
        ("supplier_name", "   "),
        ("expected_delivery_date", "20-12-2026"),
        ("expected_delivery_date", "2026-02-30"),
    ])
    def test_create_purchase_order_invalid_input(self, client, po_payload, field, value):
        """Test invalid PO input is rejected and nothing is stored."""
        po_payload[field] = value
        response = client.post("/api/purchase-orders", json=po_payload)
        assert response.status_code == 422
        assert client.get("/api/purchase-orders").json() == []


class TestTaskEndpoints:
    """Test suite for task endpoints."""

    def test_get_tasks_empty(self, client):
        """Test listing tasks when none exist (previously a 404)."""
        response = client.get("/api/tasks")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_task(self, client):
        """Test creating a task."""
        response = client.post(
            "/api/tasks",
            json={"title": "  Check Tokyo stock  ", "priority": "high", "dueDate": "2026-12-15"},
        )
        assert response.status_code == 201

        task = response.json()
        assert task["id"] == "task-1"
        assert task["title"] == "Check Tokyo stock"  # trimmed
        assert task["priority"] == "high"
        assert task["dueDate"] == "2026-12-15"
        assert task["status"] == "pending"

    def test_task_priority_defaults_to_medium(self, client):
        """Test priority is optional and defaults to medium."""
        response = client.post("/api/tasks", json={"title": "Review POs", "dueDate": "2026-12-15"})
        assert response.status_code == 201
        assert response.json()["priority"] == "medium"

    def test_tasks_listed_newest_first(self, client):
        """Test new tasks appear at the top of the list."""
        client.post("/api/tasks", json={"title": "First", "dueDate": "2026-12-15"})
        client.post("/api/tasks", json={"title": "Second", "dueDate": "2026-12-16"})

        titles = [t["title"] for t in client.get("/api/tasks").json()]
        assert titles == ["Second", "First"]

    def test_toggle_task(self, client):
        """Test toggling a task to completed and back to pending."""
        task_id = client.post("/api/tasks", json={"title": "Toggle me", "dueDate": "2026-12-15"}).json()["id"]

        response = client.patch(f"/api/tasks/{task_id}")
        assert response.status_code == 200
        assert response.json()["status"] == "completed"

        response = client.patch(f"/api/tasks/{task_id}")
        assert response.json()["status"] == "pending"

    def test_delete_task(self, client):
        """Test deleting a task removes it from the list."""
        task_id = client.post("/api/tasks", json={"title": "Delete me", "dueDate": "2026-12-15"}).json()["id"]

        response = client.delete(f"/api/tasks/{task_id}")
        assert response.status_code == 204
        assert client.get("/api/tasks").json() == []

    @pytest.mark.parametrize("method", ["patch", "delete"])
    def test_nonexistent_task(self, client, method):
        """Test toggling or deleting a task that doesn't exist."""
        response = getattr(client, method)("/api/tasks/task-999")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    @pytest.mark.parametrize("payload", [
        {"title": "", "dueDate": "2026-12-15"},
        {"title": "   ", "dueDate": "2026-12-15"},
        {"title": "Bad priority", "priority": "urgent", "dueDate": "2026-12-15"},
        {"title": "Bad date", "dueDate": "15/12/2026"},
        {"title": "No date"},
    ])
    def test_create_task_invalid_input(self, client, payload):
        """Test invalid task input is rejected and nothing is stored."""
        response = client.post("/api/tasks", json=payload)
        assert response.status_code == 422
        assert client.get("/api/tasks").json() == []
