import os
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from app.rag_pipeline import load_index, retrieve
from dotenv import load_dotenv
import requests
import hashlib
from datetime import datetime, timedelta

load_dotenv()

app = FastAPI()

# Query cache: stores {query_hash: (answer, sources, timestamp)}
query_cache = {}
CACHE_EXPIRY_HOURS = 24

print("Loading index...")
index, embeddings, chunks, model, bm25 = load_index()
print("Index loaded successfully!")

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY is not set. Check your .env file.")

class QueryRequest(BaseModel):
    question: str

def get_cache_key(question: str) -> str:
    """Generate cache key from question"""
    return hashlib.md5(question.lower().strip().encode()).hexdigest()

def get_from_cache(question: str):
    """Get cached response if available and not expired"""
    cache_key = get_cache_key(question)
    if cache_key in query_cache:
        answer, sources, timestamp = query_cache[cache_key]
        if datetime.now() - timestamp < timedelta(hours=CACHE_EXPIRY_HOURS):
            return {"answer": answer, "sources": sources, "cached": True}
    return None

def save_to_cache(question: str, answer: str, sources: list):
    """Save response to cache"""
    cache_key = get_cache_key(question)
    query_cache[cache_key] = (answer, sources, datetime.now())

@app.get("/")
def home():
    return {
        "message": "RAG HR Chatbot is running",
        "cache_size": len(query_cache),
        "total_chunks": len(chunks)
    }

@app.post("/query")
def query_llm(question: str = None, request: QueryRequest = None):
    # Accept both query param and request body
    if request and request.question:
        q = request.question
    elif question:
        q = question
    else:
        raise HTTPException(status_code=400, detail="No question provided")
    
    # Check cache first
    cached_response = get_from_cache(q)
    if cached_response:
        return cached_response
    
    try:
        # Retrieve relevant documents with re-ranking
        retrieved_results = retrieve(q, index, model, chunks, bm25, top_k=3)
        
        # Extract chunks and scores
        retrieved_docs = [doc for doc, score in retrieved_results]
        scores = [float(score) for doc, score in retrieved_results]
        
        context = "\n\n".join([f"[Source {i+1}]:\n{doc}" for i, doc in enumerate(retrieved_docs)])

        # Call Groq API
        payload = {
            "model": "llama-3.3-70b-versatile",
            "messages": [
                {
                    "role": "system", 
                    "content": "You are an HR policy assistant. Answer questions accurately based on the provided context. If the answer is not in the context, say so."
                },
                {
                    "role": "user", 
                    "content": f"Context:\n{context}\n\nQuestion: {q}\n\nProvide a clear and concise answer based on the context above."
                }
            ],
            "temperature": 0.3,
            "max_tokens": 500
        }
        headers = {
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json"
        }
        response = requests.post(GROQ_API_URL, json=payload, headers=headers)

        if response.status_code != 200:
            return {"error": f"Groq API request failed: {response.text}"}

        answer = response.json()["choices"][0]["message"]["content"]
        
        # Prepare sources with relevance scores
        sources_with_scores = [
            {
                "text": doc[:400] + "..." if len(doc) > 400 else doc,
                "relevance_score": round(score, 3)
            }
            for doc, score in zip(retrieved_docs, scores)
        ]
        
        # Save to cache
        save_to_cache(q, answer, sources_with_scores)
        
        return {
            "answer": answer,
            "sources": sources_with_scores,
            "cached": False
        }
    
    except Exception as e:
        return {"error": f"An error occurred: {str(e)}"}

@app.get("/cache/stats")
def cache_stats():
    """Get cache statistics"""
    return {
        "cached_queries": len(query_cache),
        "cache_expiry_hours": CACHE_EXPIRY_HOURS
    }

@app.post("/cache/clear")
def clear_cache():
    """Clear the query cache"""
    query_cache.clear()
    return {"message": "Cache cleared successfully"}