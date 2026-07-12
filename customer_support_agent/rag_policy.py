#rag_policy.py
from langchain_pinecone import PineconeVectorStore
from langchain_groq import ChatGroq
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnablePassthrough
from langchain_core.output_parsers import StrOutputParser
from dotenv import load_dotenv
import os

load_dotenv()

llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.1)

# ==================== EMBEDDINGS ====================
embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)

# ==================== CONNECT TO EXISTING PINECONE INDEX ====================
# NOTE: This file no longer builds/embeds the knowledge base. That happens
# once (or whenever content changes) via `ingest_policy_kb.py`, either run
# manually, via CI, or triggered through the /ingest webhook in main.py.
# This module just connects to whatever is already in the index. Doing the
# embedding here on every import was duplicating vectors in Pinecone on
# every app restart - fixed by separating ingestion from querying.
index_name = os.getenv("PINECONE_INDEX_NAME", "customer-support")

vectorstore = PineconeVectorStore(
    index_name=index_name,
    embedding=embeddings,
    namespace="support-knowledge",
)

retriever = vectorstore.as_retriever(search_kwargs={"k": 6})

# ==================== RAG PROMPT ====================
template = """You are a helpful, professional, and accurate customer support assistant.

Use the following context to answer the customer's question. 
If the answer is not in the context, say you don't have that specific information and offer to escalate to a human.

Context:
{context}

Question: {question}

Answer naturally and empathetically:"""

prompt = ChatPromptTemplate.from_template(template)

rag_chain = (
    {"context": retriever, "question": RunnablePassthrough()}
    | prompt
    | llm
    | StrOutputParser()
)


def query_knowledge_base(query: str):
    """Main tool for policy and FAQ lookup"""
    try:
        return rag_chain.invoke(query)
    except Exception as e:
        print(f"RAG Error: {e}")
        return "I don't have specific information about that right now. Would you like me to escalate this to a human agent?"