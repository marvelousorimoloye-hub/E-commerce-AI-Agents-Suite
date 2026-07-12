#tools/inventory.py
"""
Inventory lookup + complementary-product search.

NOTE on separation of concerns (same pattern as the support agent's
rag_policy.py / ingest_policy_kb.py split):
- index_inventory() BUILDS/upserts the Pinecone index. Run it on demand
  (e.g. `python index.py`) whenever INVENTORY changes - not on import.
- get_complementary_products() only QUERIES the existing index. It never
  calls .from_documents(), so importing this module doesn't re-embed or
  duplicate vectors.
"""

from langchain_pinecone import PineconeVectorStore
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_core.documents import Document
from dotenv import load_dotenv

load_dotenv()

INDEX_NAME = "flowdryft-inventory"

INVENTORY = [
    {"name": "Wireless Headphones", "price": 129.99, "category": "audio", "stock": 45, "tags": ["wireless", "premium", "noise-cancelling"]},
    {"name": "Charging Case", "price": 29.99, "category": "accessories", "stock": 120, "tags": ["charging", "compact"]},
    {"name": "Portable Speaker", "price": 79.99, "category": "audio", "stock": 28, "tags": ["bluetooth", "outdoor"]},
    {"name": "Phone Case", "price": 19.99, "category": "accessories", "stock": 85, "tags": ["protective", "slim"]},
    {"name": "Power Bank", "price": 39.99, "category": "accessories", "stock": 62, "tags": ["fast-charge", "portable"]},
    {"name": "Bluetooth Earbuds", "price": 89.99, "category": "audio", "stock": 33, "tags": ["noise-cancelling", "sport"]},
    {"name": "Screen Protector", "price": 14.99, "category": "accessories", "stock": 150, "tags": ["anti-scratch"]},
    {"name": "Wireless Charger", "price": 34.99, "category": "accessories", "stock": 47, "tags": ["qi-certified"]},
    {"name": "Laptop Sleeve", "price": 24.99, "category": "accessories", "stock": 55, "tags": ["protective"]},
    {"name": "Smart Watch Band", "price": 19.99, "category": "wearables", "stock": 40, "tags": ["fashion"]},
]

# Built once at import time and reused - avoids reloading the embedding
# model and reconnecting to Pinecone on every single call to
# get_complementary_products() (which fires at least twice per retention
# email: once from analyzer_node, once from content_generator_node).
embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
vectorstore = PineconeVectorStore(index_name=INDEX_NAME, embedding=embeddings)


def index_inventory():
    """
    Build/rebuild the Pinecone inventory index. Run this manually (e.g. via
    `python index.py`) whenever INVENTORY changes - do not call this from
    request-serving code, or you'll re-embed and duplicate vectors on every
    import/restart.
    """
    docs = [
        Document(
            page_content=(
                f"{item['name']} (${item['price']}) - {item['category']} - "
                f"Stock: {item['stock']} - {', '.join(item['tags'])}"
            ),
            metadata=item,
        )
        for item in INVENTORY
    ]

    PineconeVectorStore.from_documents(docs, embeddings, index_name=INDEX_NAME)
    print(f"✅ Inventory ({len(docs)} items) indexed into '{INDEX_NAME}'")


def get_complementary_products(bought_products, k=3):
    """Query the existing index for products that pair with what was bought."""
    if not bought_products:
        return []

    query = f"Complementary products to {', '.join(bought_products)} that are in stock"
    results = vectorstore.similarity_search(query, k=k)
    return [doc.metadata for doc in results if doc.metadata.get("stock", 0) > 5]