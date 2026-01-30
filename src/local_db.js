import express from "express";
import fs from "fs";
import path from "path";
import fetch from "node-fetch";

const app = express();
app.use(express.json());

const DB_DIR = "./db_client_files";
if (!fs.existsSync(DB_DIR)) fs.mkdirSync(DB_DIR);



const NODES = [
  { id: "node1", host: "localhost", port: 8080, hash_range: [0, 51] },
  { id: "node2", host: "localhost", port: 8081, hash_range: [52, 102] },
  { id: "node3", host: "localhost", port: 8082, hash_range: [103, 153] },
  { id: "node4", host: "localhost", port: 8083, hash_range: [154, 204] },
  { id: "node5", host: "localhost", port: 8084, hash_range: [205, 255] },
];

const REPLICA_FACTOR = 3;
const SYNC_INTERVAL = 5000; // 5 seconds


const clientStatus = new Map();



function dbFile(clientID) {
  return path.join(DB_DIR, `${clientID}.json`);
}

function loadDB(clientID) {
  const file = dbFile(clientID);
  if (!fs.existsSync(file)) {
    const emptyDB = { 
      clientID, 
      lists: [], 
      items: [],
      pendingOperations: []
    };
    fs.writeFileSync(file, JSON.stringify(emptyDB, null, 2));
    return emptyDB;
  }
  const db = JSON.parse(fs.readFileSync(file));

  if (!db.pendingOperations) {
    db.pendingOperations = [];
  }
  return db;
}

function saveDB(clientID, db) {
  const file = dbFile(clientID);
  fs.writeFileSync(file, JSON.stringify(db, null, 2));
}

function isClientOnline(clientID) {
  const status = clientStatus.get(clientID);
  return status ? status.online : true; 
}

function setClientOnline(clientID, online) {
  clientStatus.set(clientID, { online });
  console.log(`Client ${clientID} is now ${online ? 'ONLINE' : 'OFFLINE'}`);
}

// ==================== HASH ROUTING ====================

function hashListId(listId) {
  let hash = 0;
  for (let i = 0; i < listId.length; i++) {
    hash = ((hash << 5) - hash) + listId.charCodeAt(i);
    hash = hash & 0x7FFFFFFF;
  }
  return Math.abs(hash) % 256;
}

function getNodeForList(listId) {
  const hashValue = hashListId(listId);
  for (const node of NODES) {
    if (hashValue >= node.hash_range[0] && hashValue <= node.hash_range[1]) {
      return node;
    }
  }
  return NODES[0];
}

function getReplicaNodes(listId) {
  const sortedNodes = [...NODES].sort((a, b) => a.hash_range[0] - b.hash_range[0]);
  const mainNode = getNodeForList(listId);
  const startIndex = sortedNodes.findIndex(n => n.id === mainNode.id);
  
  const replicas = [];
  for (let i = 0; i < REPLICA_FACTOR; i++) {
    const idx = (startIndex + i) % sortedNodes.length;
    replicas.push(sortedNodes[idx]);
  }
  return replicas;
}

function getNodeUrl(node) {
  return `http://${node.host}:${node.port}`;
}

// ==================== SYNC FUNCTIONS ====================

async function syncWithNodeFallback(nodes, payload) {
  for (const node of nodes) {
    try {
      const response = await fetch(`${getNodeUrl(node)}/sync`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        timeout: 5000
      });
      
      if (response.ok) {
        console.log(`Successfully synced with node ${node.id}`);
        return await response.json();
      }
    } catch (err) {
      console.warn(`Failed to sync with ${node.id}, trying next...`);
    }
  }
  throw new Error("All nodes failed");
}

async function syncListsToCloud(clientID, db) {
  // Group lists and items by their target node
  const nodeData = {};
  NODES.forEach(node => nodeData[node.id] = { 
    lists: [], 
    items: [], 
    list_ids: [] 
  });
  
  // Add all lists the client knows about (for pulling updates)
  for (const list of db.lists) {
    const node = getNodeForList(list.id);
    
    // Always add to list_ids to request data
    if (!nodeData[node.id].list_ids.includes(list.id)) {
      nodeData[node.id].list_ids.push(list.id);
    }
    
    // Only send if updated locally
    if (list.updated) {
      nodeData[node.id].lists.push(list);
    }
  }
  
  // Add items with updates
  for (const item of db.items) {
    if (!item.list_id) continue;
    
    const node = getNodeForList(item.list_id);
    
    // Ensure list_id is in the request
    if (!nodeData[node.id].list_ids.includes(item.list_id)) {
      nodeData[node.id].list_ids.push(item.list_id);
    }
    
    // Only send if updated locally
    if (item.updated) {
      nodeData[node.id].items.push(item);
    }
  }
  
  // Sync with each relevant node
  for (const node of NODES) {
    const payload = nodeData[node.id];
    
    // Skip nodes with no relevant data
    if (payload.list_ids.length === 0 && payload.lists.length === 0 && payload.items.length === 0) {
      continue;
    }
    
    const replicas = payload.list_ids.length > 0 
      ? getReplicaNodes(payload.list_ids[0])
      : [node];
    
    try {
      const cloud = await syncWithNodeFallback(replicas, payload);
      
      // Merge received lists
      if (cloud.lists) {
        for (const serverList of cloud.lists) {
          const localList = db.lists.find(l => l.id === serverList.id);
          
          if (localList) {
            // Update existing list
            localList.updated = false;
            localList.name = serverList.name;
            localList.version = serverList.version;
            localList.updated_at = serverList.updated_at;
            localList.deleted = serverList.deleted;
          } else {
            // Add new list from server
            db.lists.push({
              ...serverList,
              updated: false
            });
          }
        }
      }
      
      // Merge received items
      if (cloud.items) {
        for (const serverItem of cloud.items) {
          const localItem = db.items.find(i => i.id === serverItem.id);
          
          if (localItem) {
            // Compare and merge
            const shouldUpdate = shouldAcceptServerItem(localItem, serverItem);
            
            if (shouldUpdate) {
              localItem.updated = false;
              localItem.name = serverItem.name;
              localItem.quantity_target = serverItem.quantity_target;
              localItem.quantity_acquired = serverItem.quantity_acquired;
              localItem.updated_at = serverItem.updated_at;
              localItem.deleted = serverItem.deleted;
              localItem.version = serverItem.version;
              localItem.vector_clock = serverItem.vector_clock;
            } else {
              // Keep local version but mark as needing sync
              localItem.updated = true;
            }
          } else {
            // Add new item from server
            db.items.push({
              ...serverItem,
              updated: false
            });
          }
        }
      }
      
      console.log(`Synced with node ${node.id}: ${cloud.lists?.length || 0} lists, ${cloud.items?.length || 0} items`);
      
    } catch (err) {
      console.warn(`Failed to sync with shard ${node.id}:`, err.message);
    }
  }
  
  // Save updated DB
  saveDB(clientID, db);
}

function shouldAcceptServerItem(localItem, serverItem) {
  // If local item is not updated, always accept server
  if (!localItem.updated) {
    return true;
  }
  
  // Compare vector clocks
  const localVC = localItem.vector_clock || {};
  const serverVC = serverItem.vector_clock || {};
  
  let serverNewer = false;
  let localNewer = false;
  
  const allClients = new Set([...Object.keys(localVC), ...Object.keys(serverVC)]);
  
  for (const client of allClients) {
    const l = localVC[client] || 0;
    const s = serverVC[client] || 0;
    
    if (s > l) serverNewer = true;
    if (l > s) localNewer = true;
  }
  
  // Server dominates
  if (serverNewer && !localNewer) return true;
  
  // Local dominates
  if (localNewer && !serverNewer) return false;
  
  // LWW IMPLEMENTATION
  if (serverItem.updated_at > localItem.updated_at) return true;
  if (serverItem.updated_at < localItem.updated_at) return false;
  
  return serverItem.version > localItem.version;
}

async function processPendingOperations(clientID, db) {
  if (db.pendingOperations.length === 0) return;
  
  console.log(`Processing ${db.pendingOperations.length} pending operations for ${clientID}`);
  

  db.pendingOperations = [];
  saveDB(clientID, db);
}

// ==================== API ENDPOINTS ====================

// Get/Set online status
app.get("/status", (req, res) => {
  const clientID = req.query.clientID;
  if (!clientID) return res.status(400).json({ error: "clientID required" });
  
  res.json({ 
    clientID, 
    online: isClientOnline(clientID) 
  });
});

app.post("/status", (req, res) => {
  const clientID = req.query.clientID;
  const online = req.query.online === 'true';
  
  if (!clientID) return res.status(400).json({ error: "clientID required" });
  
  setClientOnline(clientID, online);
  
  // If going online, trigger sync
  if (online) {
    const db = loadDB(clientID);
    processPendingOperations(clientID, db).then(() => {
      syncListsToCloud(clientID, db);
    });
  }
  
  res.json({ clientID, online });
});

// Get full database
app.get("/db", async (req, res) => {
  const clientID = req.query.clientID;
  if (!clientID) return res.status(400).json({ error: "clientID required" });
  
  const db = loadDB(clientID);
  
  // If online, sync with cloud first
  if (isClientOnline(clientID)) {
    try {
      await syncListsToCloud(clientID, db);
    } catch (err) {
      console.warn("Sync failed, returning local data:", err.message);
    }
  }
  
  // Filter out deleted items for response
  const response = {
    clientID: db.clientID,
    lists: db.lists.filter(l => !l.deleted),
    items: db.items.filter(i => !i.deleted),
    online: isClientOnline(clientID)
  };
  
  res.json(response);
});

// Save full database
app.post("/db", (req, res) => {
  const clientID = req.query.clientID;
  if (!clientID) return res.status(400).json({ error: "clientID required" });
  
  saveDB(clientID, req.body);
  res.json({ ok: true });
});

// Add a new list
app.post("/db/add-list", async (req, res) => {
  const { clientID, name } = req.query;
  if (!clientID || !name) {
    return res.status(400).json({ error: "clientID and name required" });
  }
  
  const db = loadDB(clientID);
  const id = crypto.randomUUID();
  
  const newList = {
    id,
    name,
    updated: true,
    version: 1,
    deleted: false,
    updated_at: Date.now() / 1000, 
  };
  
  db.lists.push(newList);
  saveDB(clientID, db);
  
  // If online, sync immediately
  if (isClientOnline(clientID)) {
    try {
      await syncListsToCloud(clientID, db);
    } catch (err) {
      console.warn("Sync failed, list saved locally:", err.message);
    }
  } else {
    // Add to pending operations
    db.pendingOperations.push({ type: 'add-list', listId: id, timestamp: Date.now() });
    saveDB(clientID, db);
  }
  
  res.json({ ok: true, list: newList });
});

// Join an existing list by ID
app.post("/db/join-list", async (req, res) => {
  const { clientID, listId } = req.query;
  if (!clientID || !listId) {
    return res.status(400).json({ error: "clientID and listId required" });
  }
  
  const db = loadDB(clientID);
  
  // Check if already have this list
  if (db.lists.find(l => l.id === listId)) {
    return res.json({ ok: true, message: "Already have this list" });
  }
  
  // If online, fetch list from server
  if (isClientOnline(clientID)) {
    const replicas = getReplicaNodes(listId);
    
    for (const node of replicas) {
      try {
        const response = await fetch(`${getNodeUrl(node)}/pull/${listId}`, {
          timeout: 5000
        });
        
        if (response.ok) {
          const data = await response.json();
          
          // Add list
          db.lists.push({
            ...data.list,
            updated: false
          });
          
          // Add items
          for (const item of data.items) {
            if (!db.items.find(i => i.id === item.id)) {
              db.items.push({
                ...item,
                updated: false
              });
            }
          }
          
          saveDB(clientID, db);
          return res.json({ ok: true, list: data.list, items: data.items });
        }
      } catch (err) {
        console.warn(`Failed to fetch list from ${node.id}`);
      }
    }
    
    return res.status(404).json({ error: "List not found on any node" });
  } else {
    // Offline - add placeholder list
    db.lists.push({
      id: listId,
      name: "Loading...",
      updated: false,
      version: 0,
      deleted: false,
      updated_at: 0,
      pendingJoin: true
    });
    db.pendingOperations.push({ type: 'join-list', listId, timestamp: Date.now() });
    saveDB(clientID, db);
    
    return res.json({ ok: true, message: "List will be synced when online" });
  }
});

// Add a new item to a list
app.post("/db/add-item", async (req, res) => {
  const { clientID, listId, name, quantity_target } = req.query;
  if (!clientID || !listId || !name) {
    return res.status(400).json({ error: "clientID, listId, and name required" });
  }
  
  const db = loadDB(clientID);
  const id = crypto.randomUUID();
  
  const newItem = {
    id,
    list_id: listId,
    name,
    quantity_target: Number(quantity_target) || 1,
    quantity_acquired: 0,
    updated: true,
    deleted: false,
    version: 1,
    updated_at: Date.now() / 1000,
    vector_clock: { [clientID]: 1 }
  };
  
  db.items.push(newItem);
  saveDB(clientID, db);
  

  if (isClientOnline(clientID)) {
    try {
      await syncListsToCloud(clientID, db);
    } catch (err) {
      console.warn("Sync failed, item saved locally:", err.message);
    }
  } else {
    db.pendingOperations.push({ type: 'add-item', itemId: id, timestamp: Date.now() });
    saveDB(clientID, db);
  }
  
  res.json({ ok: true, item: newItem });
});


app.post("/db/update-item", async (req, res) => {
  const { clientID, itemId, quantity_acquired } = req.query;
  if (!clientID || !itemId || quantity_acquired === undefined) {
    return res.status(400).json({ error: "clientID, itemId, and quantity_acquired required" });
  }
  
  const db = loadDB(clientID);
  const item = db.items.find(i => i.id === itemId);
  
  if (!item) {
    return res.status(404).json({ error: "Item not found" });
  }
  

  const newQty = Number(quantity_acquired);
  item.quantity_acquired = newQty;
  item.updated = true;
  item.updated_at = Date.now() / 1000;
  item.version = (item.version || 1) + 1;
  
  // Update vector clock
  if (!item.vector_clock) item.vector_clock = {};
  item.vector_clock[clientID] = (item.vector_clock[clientID] || 0) + 1;
  
  saveDB(clientID, db);
  
  // If online, sync immediately
  if (isClientOnline(clientID)) {
    try {
      await syncListsToCloud(clientID, db);
    } catch (err) {
      console.warn("Sync failed, update saved locally:", err.message);
    }
  } else {
    db.pendingOperations.push({ type: 'update-item', itemId, timestamp: Date.now() });
    saveDB(clientID, db);
  }
  
  res.json({ ok: true, item });
});

// Delete item
app.post("/db/delete-item", async (req, res) => {
  const { clientID, itemId } = req.query;
  if (!clientID || !itemId) {
    return res.status(400).json({ error: "clientID and itemId required" });
  }
  
  const db = loadDB(clientID);
  const item = db.items.find(i => i.id === itemId);
  
  if (!item) {
    return res.status(404).json({ error: "Item not found" });
  }
  
  // Soft delete
  item.deleted = true;
  item.updated = true;
  item.updated_at = Date.now() / 1000;
  item.version = (item.version || 1) + 1;
  
  // Update vector clock
  if (!item.vector_clock) item.vector_clock = {};
  item.vector_clock[clientID] = (item.vector_clock[clientID] || 0) + 1;
  
  saveDB(clientID, db);
  
  // If online, sync immediately
  if (isClientOnline(clientID)) {
    try {
      await syncListsToCloud(clientID, db);
    } catch (err) {
      console.warn("Sync failed, delete saved locally:", err.message);
    }
  } else {
    db.pendingOperations.push({ type: 'delete-item', itemId, timestamp: Date.now() });
    saveDB(clientID, db);
  }
  
  res.json({ ok: true });
});

// Delete list
app.post("/db/delete-list", async (req, res) => {
  const { clientID, listId } = req.query;
  if (!clientID || !listId) {
    return res.status(400).json({ error: "clientID and listId required" });
  }
  
  const db = loadDB(clientID);
  const list = db.lists.find(l => l.id === listId);
  
  if (!list) {
    return res.status(404).json({ error: "List not found" });
  }
  
  // Soft delete list
  list.deleted = true;
  list.updated = true;
  list.updated_at = Date.now() / 1000;
  list.version = (list.version || 1) + 1;

  for (const item of db.items.filter(i => i.list_id === listId)) {
    item.deleted = true;
    item.updated = true;
    item.updated_at = Date.now() / 1000;
  }
  
  saveDB(clientID, db);
  
  // If online, sync immediately
  if (isClientOnline(clientID)) {
    try {
      await syncListsToCloud(clientID, db);
    } catch (err) {
      console.warn("Sync failed, delete saved locally:", err.message);
    }
  } else {
    db.pendingOperations.push({ type: 'delete-list', listId, timestamp: Date.now() });
    saveDB(clientID, db);
  }
  
  res.json({ ok: true });
});


app.post("/db/sync", async (req, res) => {
  const { clientID } = req.query;
  if (!clientID) {
    return res.status(400).json({ error: "clientID required" });
  }
  
  if (!isClientOnline(clientID)) {
    return res.status(400).json({ error: "Client is offline" });
  }
  
  const db = loadDB(clientID);
  
  try {
    await syncListsToCloud(clientID, db);
    res.json({ ok: true, message: "Sync completed" });
  } catch (err) {
    res.status(500).json({ error: "Sync failed", details: err.message });
  }
});


app.get("/users", (req, res) => {
  const files = fs.readdirSync(DB_DIR);
  const ids = files
    .filter(f => f.endsWith(".json"))
    .map(f => f.replace(".json", ""));
  res.json(ids);
});



// SYNC for online clients
setInterval(async () => {
  const files = fs.readdirSync(DB_DIR);
  
  for (const file of files) {
    if (!file.endsWith('.json')) continue;
    
    const clientID = file.replace('.json', '');
    
    if (isClientOnline(clientID)) {
      try {
        const db = loadDB(clientID);
        await syncListsToCloud(clientID, db);
      } catch (err) {
   
      }
    }
  }
}, SYNC_INTERVAL);


const __dirname = path.resolve();
app.use(express.static(path.join(__dirname, "public")));



const PORT = 8070;
app.listen(PORT, () => {
  console.log(`Local-first client server running on port ${PORT}`);
  console.log(`Sync interval: ${SYNC_INTERVAL}ms`);
});
