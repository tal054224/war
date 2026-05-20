from fastapi.testclient import TestClient


def test_create_item(client: TestClient):
    response = client.post(
        "/api/v1/items",
        json={"title": "Test Item", "description": "Test Description"},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Test Item"
    assert data["description"] == "Test Description"
    assert "id" in data


def test_read_items(client: TestClient):
    # Insert two items
    client.post("/api/v1/items", json={"title": "Item 1"})
    client.post("/api/v1/items", json={"title": "Item 2"})

    response = client.get("/api/v1/items")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert data[0]["title"] == "Item 1"
    assert data[1]["title"] == "Item 2"


def test_read_item(client: TestClient):
    create_res = client.post("/api/v1/items", json={"title": "Single Item"})
    item_id = create_res.json()["id"]

    response = client.get(f"/api/v1/items/{item_id}")
    assert response.status_code == 200
    assert response.json()["title"] == "Single Item"


def test_read_item_not_found(client: TestClient):
    response = client.get("/api/v1/items/9999")
    assert response.status_code == 404
    assert response.json()["detail"] == "Item not found"


def test_update_item(client: TestClient):
    create_res = client.post("/api/v1/items", json={"title": "Old Name", "description": "Old Desc"})
    item_id = create_res.json()["id"]

    response = client.put(
        f"/api/v1/items/{item_id}",
        json={"title": "New Name"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "New Name"
    # Description should remain unchanged (since it wasn't specified in update request body)
    assert data["description"] == "Old Desc"


def test_delete_item(client: TestClient):
    create_res = client.post("/api/v1/items", json={"title": "To Delete"})
    item_id = create_res.json()["id"]

    delete_res = client.delete(f"/api/v1/items/{item_id}")
    assert delete_res.status_code == 200

    # Ensure it's gone
    get_res = client.get(f"/api/v1/items/{item_id}")
    assert get_res.status_code == 404
