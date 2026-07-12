"""
ingest_policy_kb.py

Builds/rebuilds the Pinecone knowledge base used by rag_policy.py.

Two ways to run this:

1. CLI (manual or CI pipeline step):
       python ingest_policy_kb.py
       python ingest_policy_kb.py --no-reset   # append instead of clearing first

2. Imported and called from main.py's /ingest webhook, so n8n can trigger a
   re-ingestion whenever the KB source content changes.

IMPORTANT: This does the embedding + upsert work. rag_policy.py (used on
every request) never calls this - it only connects to whatever is already
in the index. Keeping these separate is what avoids duplicate vectors from
piling up in Pinecone on every app restart.
"""

import argparse
import os
import sys

from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_pinecone import PineconeVectorStore
from langchain_text_splitters import RecursiveCharacterTextSplitter

load_dotenv()

embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)

# ==================== KNOWLEDGE BASE SOURCE DOCUMENTS ====================
documents = [
    # Core Policies
    "Return window is 30 days from the date of purchase for most items.",
    "Items must be unused, in original packaging, with all tags attached to qualify for return.",
    "Damaged or defective items are eligible for return within 14 days and receive priority label generation.",
    "Auto-approve refunds and return labels for orders under $50 with valid reason (damaged, wrong item, doesn't fit).",
    "Non-returnable items include: opened software, personalized products, used electronics, opened beauty and fragrance products.",

    # Shipping & Delivery
    "Standard shipping takes 3-7 business days. Express shipping (2-3 days) is available at checkout.",
    "Free shipping on all orders over $75. International shipping is available to selected countries.",

    # Common FAQs
    "Q: Can I return a product if it doesn't fit? A: Yes, as long as it's within 30 days and in original condition with tags attached.",
    "Q: What should I do if my order arrived damaged? A: Take clear photos and contact us immediately. We will send a prepaid return label.",
    "Q: How long does a refund take? A: Refunds are processed within 3-5 business days after we receive the returned item.",
    "Q: Do you offer exchanges? A: Yes, exchanges are available within the return window for size or color issues.",

    # Escalation & Support
    "Escalate immediately if the customer mentions lawyer, legal action, sue, court, fraud, scam, or police.",
    "Escalate any customer showing 'angry' sentiment with 'high' urgency.",
]

INDEX_NAME = os.getenv("PINECONE_INDEX_NAME", "customer-support")
NAMESPACE = "support-knowledge"


def build_index(reset: bool = True) -> dict:
    """
    Embed `documents` and upsert into Pinecone.

    reset=True clears existing vectors in the namespace first, so repeated
    runs (manual, CI, or via the n8n webhook) don't accumulate duplicates.

    Returns a small summary dict - useful as an HTTP response body when
    called from main.py's /ingest endpoint.
    """
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=700, chunk_overlap=100)
    splits = text_splitter.create_documents(documents)

    cleared = False
    if reset:
        try:
            existing = PineconeVectorStore(
                index_name=INDEX_NAME,
                embedding=embeddings,
                namespace=NAMESPACE,
            )
            existing.delete(delete_all=True)
            cleared = True
        except Exception as e:
            # Namespace may not exist yet on first run - that's fine
            print(f"Skipping clear step (likely first run): {e}")

    PineconeVectorStore.from_documents(
        documents=splits,
        embedding=embeddings,
        index_name=INDEX_NAME,
        namespace=NAMESPACE,
    )

    summary = {
        "status": "ok",
        "index": INDEX_NAME,
        "namespace": NAMESPACE,
        "chunks_ingested": len(splits),
        "cleared_existing": cleared,
    }
    print(f"✅ Ingested {summary['chunks_ingested']} chunks into "
          f"'{INDEX_NAME}' / '{NAMESPACE}' (cleared_existing={cleared})")
    return summary


def _cli():
    parser = argparse.ArgumentParser(description="Build/rebuild the Pinecone policy KB.")
    parser.add_argument(
        "--no-reset",
        action="store_true",
        help="Append to the existing namespace instead of clearing it first.",
    )
    args = parser.parse_args()

    try:
        build_index(reset=not args.no_reset)
    except Exception as e:
        print(f"❌ Ingestion failed: {e}")
        sys.exit(1)  # non-zero exit so a CI step fails loudly


if __name__ == "__main__":
    _cli()