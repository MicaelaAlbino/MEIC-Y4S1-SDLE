CREATE TABLE IF NOT EXISTS shopping_list (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    updated_at REAL DEFAULT 0,
    version INTEGER DEFAULT 1,
    deleted INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS shopping_item (
    id TEXT PRIMARY KEY,
    list_id TEXT NOT NULL,
    name TEXT NOT NULL,
    quantity_target INTEGER DEFAULT 1,
    quantity_acquired INTEGER DEFAULT 0,
    updated_at REAL DEFAULT 0,
    version INTEGER DEFAULT 1,
    deleted INTEGER DEFAULT 0,
    vector_clock TEXT DEFAULT '{}',
    FOREIGN KEY (list_id) REFERENCES shopping_list(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_item_list_id ON shopping_item(list_id);
CREATE INDEX IF NOT EXISTS idx_list_deleted ON shopping_list(deleted);
CREATE INDEX IF NOT EXISTS idx_item_deleted ON shopping_item(deleted);
