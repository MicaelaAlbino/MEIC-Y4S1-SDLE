from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import sqlite3
import uuid
import time
import json
import os
import sys
import aiohttp
import asyncio
from pathlib import Path
from typing import Dict, List, Optional
from hash_router import get_router

NODE_ID = os.environ.get("NODE_ID", "node1")
router = get_router()
current_node = router.get_node_by_id(NODE_ID)

if not current_node:
    print(f"Error: NODE_ID '{NODE_ID}' not found in configuration")
    sys.exit(1)

port = current_node['port']


DATA_DIR = Path(__file__).parent / "data" / NODE_ID
DATA_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Shopping List API")



def hash_key(list_id: str) -> int:
    """Hash a list ID to a value between 0-255"""
    hash_value = 0
    for ch in list_id:
        hash_value = ((hash_value << 5) - hash_value) + ord(ch)
        hash_value = hash_value & 0x7FFFFFFF
    return abs(hash_value) % 256


def get_replica_set(list_id: str, NODES, REPLICA_FACTOR=3):
    """Returns N nodes responsible for this list"""
    h = hash_key(list_id)
    sorted_nodes = sorted(NODES, key=lambda n: n["hash_range"][0])
    
    primary_index = 0
    for idx, node in enumerate(sorted_nodes):
        start, end = node["hash_range"]
        if start <= h <= end:
            primary_index = idx
            break
    
    replicas = []
    for i in range(REPLICA_FACTOR):
        replicas.append(sorted_nodes[(primary_index + i) % len(sorted_nodes)])
    
    return replicas


def get_current_timestamp():
    """Returns current timestamp as Julian day"""
    return time.time() / 86400.0 + 2440587.5


def serialize_vc(vc: dict) -> str:
  
    return json.dumps(vc or {})


def deserialize_vc(vc_str) -> dict:
   
    if isinstance(vc_str, dict):
        return vc_str
    return json.loads(vc_str or "{}")


def vector_clock_compare(server_item, client_item):
   
    server_vc = deserialize_vc(server_item.get("vector_clock", {}))
    client_vc = client_item.get("vector_clock", {})
    
    if isinstance(client_vc, str):
        client_vc = deserialize_vc(client_vc)
    
    server_newer = False
    client_newer = False
    
    all_clients = set(server_vc.keys()) | set(client_vc.keys())
    
    for client in all_clients:
        s = server_vc.get(client, 0)
        c = client_vc.get(client, 0)
        
        if s > c:
            server_newer = True
        elif c > s:
            client_newer = True
    
    if not server_newer and not client_newer:
        return "equal"
    if server_newer and not client_newer:
        return "server_dominates"
    if client_newer and not server_newer:
        return "client_dominates"
    return "concurrent"


def lww_compare(server_item, client_item):
    """Last Writer Wins comparison using timestamp + version"""
    server_ts = server_item.get('updated_at', 0)
    client_ts = client_item.get('updated_at', 0)
    
    server_ver = server_item.get('version', 0)
    client_ver = client_item.get('version', 0)
    
    if client_ts > server_ts:
        return True  # Client wins
    elif client_ts < server_ts:
        return False  # Server wins
    else:
        return client_ver > server_ver


def check_list_ownership(list_id: str):
    """Check if this node should handle this list"""
    if not router.is_list_in_current_node(list_id, NODE_ID):
        # Check if we're a replica for this list
        if router.is_replica_for_list(list_id, NODE_ID):
            return  
        
        target_node = router.get_node_for_list(list_id)
        target_url = router.get_node_url(target_node)
        raise HTTPException(
            status_code=301,
            detail=f"List {list_id} belongs to {target_node['id']}",
            headers={"Location": target_url}
        )


# ==================== REPLICATION ====================

async def propagate_update(lists: List[Dict], items: List[Dict]):
    """Propagate updates to replica nodes"""
    NODES = router.nodes
    
    # Find all lists involved
    lists_updated = set()
    for lst in lists:
        lists_updated.add(lst["id"])
    for item in items:
        lists_updated.add(item["list_id"])
    

    replicas = set()
    for list_id in lists_updated:
        for n in get_replica_set(list_id, NODES):
            if n["id"] != NODE_ID:
                replicas.add(n["id"])
    
    replicas = [router.get_node_by_id(r) for r in replicas]
    
    async with aiohttp.ClientSession() as session:
        for node in replicas:
            # Filter lists and items for this node
            node_lists = [l for l in lists if node["id"] in [n["id"] for n in get_replica_set(l["id"], NODES)]]
            node_items = [i for i in items if node["id"] in [n["id"] for n in get_replica_set(i["list_id"], NODES)]]
            
            payload = {
                "nodeID": NODE_ID,
                "lists": node_lists,
                "items": node_items
            }
            
            url = f"http://{node['host']}:{node['port']}/internal/sync"
            try:
                async with session.post(url, json=payload, timeout=5) as resp:
                    if resp.status == 200:
                        print(f"[OK] Replicated to {node['id']}")
                    else:
                        print(f"[FAIL] {node['id']} returned {resp.status}")
            except Exception as e:
                print(f"[ERR] Could not replicate to {node['id']}: {e}")


@app.post("/internal/sync")
async def internal_sync(data: Dict):
    """Receive updates from another node"""
    print(f"[SYNC] Received update from {data.get('nodeID')}")
    response = await sync(data, internal=True)
    return response



app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)



DB_PATH = DATA_DIR / "shopping_list.db"
SCHEMA_PATH = Path(__file__).parent.parent / "data" / "schema.sql"

with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
    schema = f.read()

connection = sqlite3.connect(DB_PATH)
connection.executescript(schema)
connection.close()




class ShoppingList(BaseModel):
    name: str

class ShoppingItem(BaseModel):
    name: str
    quantity_target: int = 1



@app.get("/")
def home():
    return {"message": "Shopping List API running", "node": NODE_ID}


@app.get("/node-info")
def get_node_info():
    return {
        "node_id": NODE_ID,
        "port": port,
        "hash_range": current_node['hash_range'],
        "status": "active"
    }


@app.get("/health")
def health_check():
    return {"status": "healthy", "node_id": NODE_ID}


@app.get("/lists")
def list_all_lists():
    """Get all lists on this node"""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM shopping_list WHERE deleted = 0")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


@app.post("/lists")
async def create_list(data: ShoppingList):
    """Create a new shopping list"""
    list_id = str(uuid.uuid4())
    
    # Check if this node should handle this list
    if not router.is_list_in_current_node(list_id, NODE_ID):
        target_node = router.get_node_for_list(list_id)
        target_url = router.get_node_url(target_node)
        raise HTTPException(
            status_code=301,
            detail=f"List should be created on {target_node['id']}",
            headers={"Location": f"{target_url}/lists"}
        )
    
    current_ts = get_current_timestamp()
    
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO shopping_list (id, name, updated_at, version)
        VALUES (?, ?, ?, 1)
    """, (list_id, data.name, current_ts))
    conn.commit()
    conn.close()
    
    # Propagate to replicas
    await propagate_update(
        lists=[{
            "id": list_id,
            "name": data.name,
            "updated_at": current_ts,
            "version": 1,
            "deleted": 0
        }],
        items=[]
    )
    
    return {
        "id": list_id,
        "name": data.name,
        "updated_at": current_ts,
        "version": 1
    }


@app.get("/lists/{list_id}")
def get_list(list_id: str):
    """Get a specific list"""
    check_list_ownership(list_id)
    
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM shopping_list WHERE id = ? AND deleted = 0", (list_id,))
    row = cursor.fetchone()
    conn.close()
    
    if not row:
        raise HTTPException(404, f"List {list_id} not found")
    
    return dict(row)


@app.get("/lists/{list_id}/items")
def get_items(list_id: str):
    """Get all items in a list"""
    check_list_ownership(list_id)
    
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM shopping_item WHERE list_id = ? AND deleted = 0", (list_id,))
    items = cursor.fetchall()
    conn.close()
    
    result = []
    for item in items:
        item_dict = dict(item)
        item_dict['vector_clock'] = deserialize_vc(item_dict.get('vector_clock', '{}'))
        result.append(item_dict)
    
    return result


@app.post("/lists/{list_id}/items")
async def add_item(list_id: str, item: ShoppingItem):
    """Add an item to a list"""
    check_list_ownership(list_id)
    
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    cursor = conn.cursor()
    
    # Check if list exists
    cursor.execute("SELECT id FROM shopping_list WHERE id = ? AND deleted = 0", (list_id,))
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(404, f"List {list_id} not found")
    
    item_id = str(uuid.uuid4())
    current_ts = get_current_timestamp()
    initial_vc = serialize_vc({NODE_ID: 1})
    
    cursor.execute("""
        INSERT INTO shopping_item (id, list_id, name, quantity_target, quantity_acquired, updated_at, version, vector_clock)
        VALUES (?, ?, ?, ?, 0, ?, 1, ?)
    """, (item_id, list_id, item.name, item.quantity_target, current_ts, initial_vc))
    conn.commit()
    conn.close()
    
    # Propagate to replicas
    await propagate_update(
        lists=[],
        items=[{
            "id": item_id,
            "list_id": list_id,
            "name": item.name,
            "quantity_target": item.quantity_target,
            "quantity_acquired": 0,
            "updated_at": current_ts,
            "version": 1,
            "deleted": 0,
            "vector_clock": {NODE_ID: 1}
        }]
    )
    
    return {
        "id": item_id,
        "list_id": list_id,
        "name": item.name,
        "quantity_target": item.quantity_target,
        "quantity_acquired": 0,
        "updated_at": current_ts,
        "version": 1,
        "vector_clock": {NODE_ID: 1}
    }


@app.delete("/lists/{list_id}")
async def delete_list(list_id: str):
    """Delete a list (soft delete)"""
    check_list_ownership(list_id)
    
    current_ts = get_current_timestamp()
    
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON;")
    cursor = conn.cursor()
    
    cursor.execute("SELECT version FROM shopping_list WHERE id = ?", (list_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, f"List {list_id} not found")
    
    new_version = row[0] + 1
    
    cursor.execute("""
        UPDATE shopping_list SET deleted = 1, updated_at = ?, version = ? WHERE id = ?
    """, (current_ts, new_version, list_id))
    
    # Also mark all items as deleted
    cursor.execute("""
        UPDATE shopping_item SET deleted = 1, updated_at = ? WHERE list_id = ?
    """, (current_ts, list_id))
    
    conn.commit()
    conn.close()
    
    # Propagate deletion
    await propagate_update(
        lists=[{"id": list_id, "deleted": 1, "updated_at": current_ts, "version": new_version}],
        items=[]
    )
    
    return {"status": "deleted"}


@app.post("/items/{item_id}/increase")
async def increase_quantity_acquired(item_id: str, amount: int = Query(1)):
    """Increase the acquired quantity of an item"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM shopping_item WHERE id = ? AND deleted = 0", (item_id,))
    item = cursor.fetchone()
    if not item:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
    
    item = dict(item)
    check_list_ownership(item['list_id'])
    
    new_value = min(item["quantity_acquired"] + amount, item["quantity_target"])
    current_ts = get_current_timestamp()
    new_version = item["version"] + 1
    
    # Update vector clock
    vc = deserialize_vc(item.get('vector_clock', '{}'))
    vc[NODE_ID] = vc.get(NODE_ID, 0) + 1
    
    cursor.execute("""
        UPDATE shopping_item
        SET quantity_acquired = ?, updated_at = ?, version = ?, vector_clock = ?
        WHERE id = ?
    """, (new_value, current_ts, new_version, serialize_vc(vc), item_id))
    
    conn.commit()
    conn.close()
    
    # Propagate update
    await propagate_update(
        lists=[],
        items=[{
            "id": item_id,
            "list_id": item['list_id'],
            "name": item['name'],
            "quantity_target": item['quantity_target'],
            "quantity_acquired": new_value,
            "updated_at": current_ts,
            "version": new_version,
            "deleted": 0,
            "vector_clock": vc
        }]
    )
    
    return {
        "item_id": item_id,
        "new_quantity_acquired": new_value,
        "max_quantity_target": item["quantity_target"],
        "updated_at": current_ts,
        "version": new_version
    }


@app.post("/items/{item_id}/decrease")
async def decrease_quantity_acquired(item_id: str, amount: int = Query(1)):
    """Decrease the acquired quantity of an item"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM shopping_item WHERE id = ? AND deleted = 0", (item_id,))
    item = cursor.fetchone()
    if not item:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
    
    item = dict(item)
    check_list_ownership(item['list_id'])
    
    new_value = max(item["quantity_acquired"] - amount, 0)
    current_ts = get_current_timestamp()
    new_version = item["version"] + 1
    
    # Update vector clock
    vc = deserialize_vc(item.get('vector_clock', '{}'))
    vc[NODE_ID] = vc.get(NODE_ID, 0) + 1
    
    cursor.execute("""
        UPDATE shopping_item
        SET quantity_acquired = ?, updated_at = ?, version = ?, vector_clock = ?
        WHERE id = ?
    """, (new_value, current_ts, new_version, serialize_vc(vc), item_id))
    
    conn.commit()
    conn.close()
    
    # Propagate update
    await propagate_update(
        lists=[],
        items=[{
            "id": item_id,
            "list_id": item['list_id'],
            "name": item['name'],
            "quantity_target": item['quantity_target'],
            "quantity_acquired": new_value,
            "updated_at": current_ts,
            "version": new_version,
            "deleted": 0,
            "vector_clock": vc
        }]
    )
    
    return {
        "item_id": item_id,
        "new_quantity_acquired": new_value,
        "max_quantity_target": item["quantity_target"],
        "updated_at": current_ts,
        "version": new_version
    }


@app.delete("/items/{item_id}")
async def delete_item(item_id: str):
    """Delete an item (soft delete)"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM shopping_item WHERE id = ?", (item_id,))
    item = cursor.fetchone()
    if not item:
        conn.close()
        raise HTTPException(404, f"Item {item_id} not found")
    
    item = dict(item)
    check_list_ownership(item['list_id'])
    
    current_ts = get_current_timestamp()
    new_version = item["version"] + 1
    
    # Update vector clock
    vc = deserialize_vc(item.get('vector_clock', '{}'))
    vc[NODE_ID] = vc.get(NODE_ID, 0) + 1
    
    cursor.execute("""
        UPDATE shopping_item SET deleted = 1, updated_at = ?, version = ?, vector_clock = ?
        WHERE id = ?
    """, (current_ts, new_version, serialize_vc(vc), item_id))
    
    conn.commit()
    conn.close()
    
    # Propagate deletion
    await propagate_update(
        lists=[],
        items=[{
            "id": item_id,
            "list_id": item['list_id'],
            "deleted": 1,
            "updated_at": current_ts,
            "version": new_version,
            "vector_clock": vc
        }]
    )
    
    return {"status": "deleted"}




@app.post("/sync")
async def sync(data: Dict, internal: bool = False):
    """
    Main sync endpoint - handles bidirectional sync with clients
    Uses Vector Clocks for conflict detection and LWW for resolution
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    cur = conn.cursor()
    
    client_lists: List[Dict] = data.get("lists", [])
    client_items: List[Dict] = data.get("items", [])
    requested_list_ids: List[str] = data.get("list_ids", []) 
    
    print(f"[SYNC] Node {NODE_ID} - Lists: {len(client_lists)}, Items: {len(client_items)}, Requested: {len(requested_list_ids)}")
    
    changed_lists = []
    changed_items = []
    
    # Process lists with LWW
    for client_list in client_lists:
        list_id = client_list["id"]
        
        cur.execute("SELECT * FROM shopping_list WHERE id = ?", (list_id,))
        server_list = cur.fetchone()
        
        if server_list:
            server_list = dict(server_list)
            
            if lww_compare(server_list, client_list):
                # Client wins - update server
                cur.execute("""
                    UPDATE shopping_list
                    SET name = ?, updated_at = ?, version = ?, deleted = ?
                    WHERE id = ?
                """, (
                    client_list.get("name", server_list.get("name")),
                    client_list.get("updated_at", get_current_timestamp()),
                    client_list.get("version", 1),
                    client_list.get("deleted", 0),
                    list_id
                ))
                changed_lists.append(client_list)
        else:
            # New list from client
            cur.execute("""
                INSERT OR IGNORE INTO shopping_list (id, name, updated_at, version, deleted)
                VALUES (?, ?, ?, ?, ?)
            """, (
                list_id,
                client_list.get("name"),
                client_list.get("updated_at", get_current_timestamp()),
                client_list.get("version", 1),
                client_list.get("deleted", 0)
            ))
            if not internal:
                changed_lists.append(client_list)
    
    # Process items with Vector Clock + LWW
    for client_item in client_items:
        item_id = client_item["id"]
        
        cur.execute("SELECT * FROM shopping_item WHERE id = ?", (item_id,))
        server_item = cur.fetchone()
        
        if server_item:
            server_item = dict(server_item)
            result = vector_clock_compare(server_item, client_item)
            
            should_update = False
            if result == "client_dominates":
                should_update = True
            elif result == "concurrent":
                should_update = lww_compare(server_item, client_item)
            
            if should_update:
                cur.execute("""
                    UPDATE shopping_item
                    SET list_id = ?, name = ?, quantity_target = ?,
                        quantity_acquired = ?, updated_at = ?, deleted = ?, version = ?, vector_clock = ?
                    WHERE id = ?
                """, (
                    client_item.get("list_id"),
                    client_item.get("name"),
                    client_item.get("quantity_target", 1),
                    client_item.get("quantity_acquired", 0),
                    client_item.get("updated_at", get_current_timestamp()),
                    client_item.get("deleted", 0),
                    client_item.get("version", 1),
                    serialize_vc(client_item.get("vector_clock", {})),
                    item_id
                ))
                changed_items.append(client_item)
        else:
            # New item from client
            cur.execute("""
                INSERT OR IGNORE INTO shopping_item
                (id, list_id, name, quantity_target, quantity_acquired, updated_at, deleted, version, vector_clock)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                item_id,
                client_item.get("list_id"),
                client_item.get("name"),
                client_item.get("quantity_target", 1),
                client_item.get("quantity_acquired", 0),
                client_item.get("updated_at", get_current_timestamp()),
                client_item.get("deleted", 0),
                client_item.get("version", 1),
                serialize_vc(client_item.get("vector_clock", {}))
            ))
            if not internal:
                changed_items.append(client_item)
    
    conn.commit()
    

    
    list_ids_to_return = set(requested_list_ids)
    for lst in client_lists:
        list_ids_to_return.add(lst["id"])
    

    if list_ids_to_return:
        placeholders = ','.join('?' * len(list_ids_to_return))
        cur.execute(f"SELECT * FROM shopping_list WHERE id IN ({placeholders})", list(list_ids_to_return))
    else:
        cur.execute("SELECT * FROM shopping_list")
    
    final_lists = [dict(r) for r in cur.fetchall()]
    

    final_list_ids = [l['id'] for l in final_lists]
    if final_list_ids:
        placeholders = ','.join('?' * len(final_list_ids))
        cur.execute(f"SELECT * FROM shopping_item WHERE list_id IN ({placeholders})", final_list_ids)
    else:
        cur.execute("SELECT * FROM shopping_item")
    
    rows = cur.fetchall()
    final_items = []
    for r in rows:
        item = dict(r)
        item["vector_clock"] = deserialize_vc(item.get("vector_clock", "{}"))
        final_items.append(item)
    
    conn.close()
    

    if not internal and (changed_lists or changed_items):
        await propagate_update(changed_lists, changed_items)
    
    return {
        "lists": final_lists,
        "items": final_items,
        "server_timestamp": get_current_timestamp()
    }


@app.get("/pull/{list_id}")
def pull_list_data(list_id: str):
    """Pull all data for a specific list"""
    check_list_ownership(list_id)
    
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    
    cur.execute("SELECT * FROM shopping_list WHERE id = ?", (list_id,))
    list_row = cur.fetchone()
    
    if not list_row:
        conn.close()
        raise HTTPException(404, f"List {list_id} not found")
    
    cur.execute("SELECT * FROM shopping_item WHERE list_id = ?", (list_id,))
    items = []
    for r in cur.fetchall():
        item = dict(r)
        item["vector_clock"] = deserialize_vc(item.get("vector_clock", "{}"))
        items.append(item)
    
    conn.close()
    
    return {
        "list": dict(list_row),
        "items": items
    }





STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(exist_ok=True)

if STATIC_DIR.exists():
    app.mount("/ui", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")


if __name__ == "__main__":
    import uvicorn
    print(f"Starting {NODE_ID} on port {port}")
    uvicorn.run(app, host="0.0.0.0", port=port)
