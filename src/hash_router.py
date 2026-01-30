import json
from typing import Dict, Optional, List

class HashRouter:
    def __init__(self, config_path: str = "config.json"):
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        self.nodes = self.config['nodes']
        self.replication_factor = self.config.get('replication_factor', 3)
    
    def hash_list_id(self, list_id: str) -> int:

        hash_val = 0
        for char in list_id:
            hash_val = ((hash_val << 5) - hash_val) + ord(char)
            hash_val = hash_val & 0x7FFFFFFF  
        return abs(hash_val) % 256
    
    def get_node_for_list(self, list_id: str) -> Dict:

        hash_value = self.hash_list_id(list_id)
        
        for node in self.nodes:
            start, end = node['hash_range']
            if start <= hash_value <= end:
                return node
        
        return self.nodes[0]
    
    def get_replica_nodes(self, list_id: str) -> List[Dict]:
 
        sorted_nodes = sorted(self.nodes, key=lambda n: n["hash_range"][0])
        primary = self.get_node_for_list(list_id)
        primary_index = next(i for i, n in enumerate(sorted_nodes) if n['id'] == primary['id'])
        
        replicas = []
        for i in range(self.replication_factor):
            idx = (primary_index + i) % len(sorted_nodes)
            replicas.append(sorted_nodes[idx])
        
        return replicas
    
    def get_node_url(self, node: Dict) -> str:

        return f"http://{node['host']}:{node['port']}"
    
    def get_url_for_list(self, list_id: str) -> str:

        node = self.get_node_for_list(list_id)
        return self.get_node_url(node)
    
    def is_list_in_current_node(self, list_id: str, current_node_id: str) -> bool:

        target_node = self.get_node_for_list(list_id)
        return target_node['id'] == current_node_id
    
    def is_replica_for_list(self, list_id: str, node_id: str) -> bool:
 
        replicas = self.get_replica_nodes(list_id)
        return any(r['id'] == node_id for r in replicas)
    
    def get_node_by_id(self, node_id: str) -> Optional[Dict]:

        for node in self.nodes:
            if node['id'] == node_id:
                return node
        return None
    
    def get_nodes(self) -> List[Dict]:

        return self.nodes



router = HashRouter()

def get_router() -> HashRouter:
    return router
