# import sqlite3
# import uuid

# DATA_PATH = "../data/shopping_list.db"

# with open("../data/schema.sql", "r", encoding="utf-8") as f:
#     schema = f.read()

# conn = sqlite3.connect("../data/shopping_list.db")
# conn.executescript(schema)
# conn.close()

# print("Base de dados criada com sucesso!")


# def create_shopping_list(name: str):
#     conn = sqlite3.connect(DATA_PATH)
#     cursor = conn.cursor()
#     list_id = str(uuid.uuid4())
#     cursor.execute("INSERT INTO shopping_list (id, name) VALUES (?, ?)", (list_id, name))
#     conn.commit()
#     conn.close()
#     print(f"Lista '{name}' criada com id: {list_id}")

# def add_items_to_list(list_id: str):
#     conn = sqlite3.connect(DATA_PATH)
#     cursor = conn.cursor()

#     cursor.execute("SELECT id FROM shopping_list WHERE id = ?", (list_id,))
#     if not cursor.fetchone():
#         print(f"Nenhuma lista encontrada com id '{list_id}'")
#         conn.close()
#         return

#     item_name = input("Nome do item: ")
#     quantity = int(input("Quantidade alvo (default 1): ") or 1)
#     item_id = str(uuid.uuid4())
#     cursor.execute(
#         "INSERT INTO shopping_item (id, list_id, name, quantity_target) VALUES (?, ?, ?, ?)",
#         (item_id, list_id, item_name, quantity)
#     )
#     conn.commit()
#     conn.close()
#     print(f"Item '{item_name}' adicionado à lista.")

# def list_all_lists():
#     conn = sqlite3.connect(DATA_PATH)
#     conn.row_factory = sqlite3.Row
#     cursor = conn.cursor()
#     cursor.execute("SELECT * FROM shopping_list")
#     lists = cursor.fetchall()
#     conn.close()

#     if not lists:
#         print("Nenhuma lista encontrada.")
#         return
#     print("\nListas de compras:")
#     for l in lists:
#         print(f"- {l['name']} (id: {l['id']})")

# def view_items_in_list(list_id: str):
#     conn = sqlite3.connect(DATA_PATH)
#     conn.row_factory = sqlite3.Row
#     cursor = conn.cursor()
#     cursor.execute("SELECT * FROM shopping_item WHERE list_id = ?", (list_id,))
#     items = cursor.fetchall()
#     conn.close()

#     if not items:
#         print("Nenhum item nesta lista.")
#         return
#     print(f"\nItens da lista {list_id}:")
#     for i in items:
#         print(f"- {i['name']} ({i['quantity_acquired']}/{i['quantity_target']})")

# def remove_item_from_list(list_id: str):
#     item_name = input("Nome do item a remover: ")
#     conn = sqlite3.connect(DATA_PATH)
#     cursor = conn.cursor()
#     cursor.execute("DELETE FROM shopping_item WHERE list_id = ? AND name = ?", (list_id, item_name))
#     if cursor.rowcount == 0:
#         print("Item não encontrado.")
#     else:
#         print("Item removido com sucesso.")
#     conn.commit()
#     conn.close()

# def increase_quantity_acquired(item_id: str, amount: int = 1):
#     """
#     Aumenta o quantity_acquired de um item, sem ultrapassar o quantity_target.
#     """
#     conn = sqlite3.connect(DATA_PATH)
#     conn.row_factory = sqlite3.Row
#     cursor = conn.cursor()

#     cursor.execute("SELECT quantity_acquired, quantity_target FROM shopping_item WHERE id = ?", (item_id,))
#     item = cursor.fetchone()
#     if not item:
#         conn.close()
#         raise ValueError(f"Nenhum item encontrado com id '{item_id}'")

#     new_value = min(item["quantity_acquired"] + amount, item["quantity_target"])
#     cursor.execute(
#         "UPDATE shopping_item SET quantity_acquired = ?, updated = 1, updated_date = CURRENT_TIMESTAMP WHERE id = ?",
#         (new_value, item_id)
#     )

#     conn.commit()
#     conn.close()
#     print(f"Quantidade adquirida aumentada para {new_value} (máximo {item['quantity_target']}).")
#     return new_value


# def decrease_quantity_acquired(item_id: str, amount: int = 1):
#     """
#     Diminui o quantity_acquired de um item, sem permitir valores negativos.
#     """
#     conn = sqlite3.connect(DATA_PATH)
#     conn.row_factory = sqlite3.Row
#     cursor = conn.cursor()

#     cursor.execute("SELECT quantity_acquired FROM shopping_item WHERE id = ?", (item_id,))
#     item = cursor.fetchone()
#     if not item:
#         conn.close()
#         raise ValueError(f"Nenhum item encontrado com id '{item_id}'")

#     new_value = max(item["quantity_acquired"] - amount, 0)
#     cursor.execute(
#         "UPDATE shopping_item SET quantity_acquired = ?, updated = 1, updated_date = CURRENT_TIMESTAMP WHERE id = ?",
#         (new_value, item_id)
#     )

#     conn.commit()
#     conn.close()
#     print(f"Quantidade adquirida reduzida para {new_value}.")
#     return new_value

# def remove_list(list_id: str):
#     conn = sqlite3.connect(DATA_PATH)
#     cursor = conn.cursor()
#     cursor.execute("DELETE FROM shopping_list WHERE id = ?", (list_id,))
#     conn.commit()
#     conn.close()
#     print("Lista removida com sucesso.")

# # === MENU ===
# def menu():
#     while True:
#         print("\n===== MENU =====")
#         print("1. Criar nova lista")
#         print("2. Ver todas as listas")
#         print("3. Adicionar item a uma lista")
#         print("4. Ver itens de uma lista")
#         print("5. Remover item de uma lista")
#         print("6. Remover lista")
#         print("7. Aumentar quantity_acquired de um item")
#         print("8. Diminuir quantity_acquired de um item")
#         print("0. Sair")
#         op = input("Escolhe uma opção: ")

#         if op == "1":
#             nome = input("Nome da lista: ")
#             create_shopping_list(nome)
#         elif op == "2":
#             list_all_lists()
#         elif op == "3":
#             list_id = input("ID da lista: ")
#             add_items_to_list(list_id)
#         elif op == "4":
#             list_id = input("ID da lista: ")
#             view_items_in_list(list_id)
#         elif op == "5":
#             list_id = input("ID da lista: ")
#             remove_item_from_list(list_id)
#         elif op == "6":
#             list_id = input("ID da lista: ")
#             remove_list(list_id)
#         elif op == "7":
#             item_id = input("ID do item: ")
#             amount = int(input("Quanto aumentar? (default 1): ") or 1)
#             increase_quantity_acquired(item_id, amount)
#         elif op == "8":
#             item_id = input("ID do item: ")
#             amount = int(input("Quanto diminuir? (default 1): ") or 1)
#             decrease_quantity_acquired(item_id, amount)
#         elif op == "0":
#             print("A sair...")
#             break
#         else:
#             print("Opção inválida!")

# if __name__ == "__main__":
#     menu()

import requests

URL = "http://localhost:8080"

def check_endpoint():
    resp = requests.get(f"{URL}/")
    msg = resp.json()
    print(msg)
    return msg

def view_lists():
    resp = requests.get(f"{URL}/lists")
    if resp.status_code != 200:
        print(f"Erro: {resp.status_code} {resp.text}")
        return []
    for l in resp.json():
        print(f"- {l['name']} (id: {l['id']})")
    return resp.json()


def create_list():
    name = input("Nome da lista: ")
    resp = requests.post(f"{URL}/lists", json={"name": name})
    print(resp.json())
    return resp

def add_item():
    list_id = input("ID da lista: ")
    name = input("Nome do item: ")
    quantity = int(input("Quantidade alvo (default 1): ") or 1)
    resp = requests.post(
        f"{URL}/lists/{list_id}/items",
        json={"name": name, "quantity_target": quantity}
    )
    if resp.ok:
        item = resp.json()
        print(f"Item '{item['name']}' adicionado com id {item['id']}")
    else:
        print("Erro ao adicionar item:", resp.text)

def view_items():
    list_id = input("ID da lista: ")
    resp = requests.get(f"{URL}/lists/{list_id}/items")
    if resp.ok:
        items = resp.json()
        if not items:
            print("Nenhum item nesta lista.")
            return
        print(f"\nItens da lista {list_id}:")
        for i in items:
            acquired = i.get("quantity_acquired", 0)
            target = i.get("quantity_target", 1)
            print(f"- {i['name']} ({acquired}/{target})")
    else:
        print("Erro ao procurar itens:", resp.text)

def delete_list():
    list_id = input("ID da lista: ")
    resp = requests.delete(f"{URL}/lists/{list_id}")
    if resp.ok:
        print("Lista removida com sucesso.")
    else:
        print("Erro ao remover lista:", resp.text)

def increase_quantity():
    item_id = input("ID do item: ")
    amount = input("Quanto aumentar? (default 1): ") or 1
    resp = requests.post(f"{URL}/items/{item_id}/increase", params={"amount": amount})
    if resp.status_code != 200:
        print(f"Erro: {resp.status_code} {resp.text}")
        return
    data = resp.json()
    print(f"Quantidade aumentada: {data['new_quantity_acquired']}/{data['max_quantity_target']}")

def decrease_quantity():
    item_id = input("ID do item: ")
    amount = input("Quanto diminuir? (default 1): ") or 1
    resp = requests.post(f"{URL}/items/{item_id}/decrease", params={"amount": amount})
    if resp.status_code != 200:
        print(f"Erro: {resp.status_code} {resp.text}")
        return
    data = resp.json()
    print(f"Quantidade diminuida: {data['new_quantity_acquired']}/{data['max_quantity_target']}")

def menu():
    while True:
        print("\n===== MENU =====")
        print("1. Criar nova lista")
        print("2. Ver todas as listas")
        print("3. Adicionar item a uma lista")
        print("4. Ver itens de uma lista")
        print("5. Remover lista")
        print("6. Aumentar Quantidade de item")
        print("0. Sair")
        op = input("Escolhe uma opção: ")

        if op == "1": create_list()
        elif op == "2": view_lists()
        elif op == "3": add_item()
        elif op == "4": view_items()
        elif op == "5": delete_list()
        elif op == "6": increase_quantity()
        elif op == "0":
            print("Saindo...")
            break
        else:
            print("Opção inválida!")

if __name__ == "__main__":
    menu()
