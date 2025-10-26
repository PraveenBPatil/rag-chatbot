from sentence_transformers import SentenceTransformer
import faiss
import numpy as np
from app.utils import extract_text_from_pdf
from rank_bm25 import BM25Okapi
import re

CHUNK_SIZE = 800
OVERLAP = 200

def chunk_text_smart(text):
    """Smart chunking that respects sentence boundaries"""
    # Split into sentences
    sentences = re.split(r'(?<=[.!?])\s+', text)
    
    chunks = []
    current_chunk = ""
    
    for sentence in sentences:
        # If adding this sentence would exceed chunk size
        if len(current_chunk) + len(sentence) > CHUNK_SIZE and current_chunk:
            chunks.append(current_chunk.strip())
            # Keep overlap by starting new chunk with last part of previous
            words = current_chunk.split()
            overlap_text = " ".join(words[-30:]) if len(words) > 30 else current_chunk
            current_chunk = overlap_text + " " + sentence
        else:
            current_chunk += " " + sentence
    
    # Add the last chunk
    if current_chunk.strip():
        chunks.append(current_chunk.strip())
    
    return chunks

def build_faiss_index(chunks):
    """Build FAISS index with embeddings"""
    model = SentenceTransformer("all-MiniLM-L6-v2")
    embeddings = model.encode(chunks, show_progress_bar=True)
    
    dimension = embeddings.shape[1]
    index = faiss.IndexFlatL2(dimension)
    index.add(np.array(embeddings).astype('float32'))
    
    return index, embeddings, model

def build_bm25_index(chunks):
    """Build BM25 index for re-ranking"""
    tokenized_chunks = [chunk.lower().split() for chunk in chunks]
    bm25 = BM25Okapi(tokenized_chunks)
    return bm25

def load_index():
    """Load and index the HR policy document"""
    print("Loading PDF...")
    text = extract_text_from_pdf("data/HR-Policy.pdf")
    
    print("Chunking text...")
    chunks = chunk_text_smart(text)
    print(f"Created {len(chunks)} chunks")
    
    print("Building FAISS index...")
    index, embeddings, model = build_faiss_index(chunks)
    
    print("Building BM25 index...")
    bm25 = build_bm25_index(chunks)
    
    return index, embeddings, chunks, model, bm25

def retrieve(query, index, model, chunks, bm25, top_k=5):
    """
    Retrieve and re-rank documents using hybrid search:
    1. FAISS semantic search (top 10)
    2. BM25 keyword search (top 10)
    3. Combine and re-rank by score
    """
    # FAISS semantic search
    q_emb = model.encode([query])
    distances, indices = index.search(np.array(q_emb).astype('float32'), min(10, len(chunks)))
    
    # Convert distances to similarity scores (lower distance = higher similarity)
    faiss_scores = 1 / (1 + distances[0])
    faiss_results = [(indices[0][i], faiss_scores[i]) for i in range(len(indices[0]))]
    
    # BM25 keyword search
    tokenized_query = query.lower().split()
    bm25_scores = bm25.get_scores(tokenized_query)
    bm25_top_indices = np.argsort(bm25_scores)[-10:][::-1]
    bm25_results = [(idx, bm25_scores[idx]) for idx in bm25_top_indices]
    
    # Combine scores with weights
    combined_scores = {}
    alpha = 0.6  # Weight for FAISS
    beta = 0.4   # Weight for BM25
    
    for idx, score in faiss_results:
        combined_scores[idx] = alpha * score
    
    for idx, score in bm25_results:
        # Normalize BM25 scores
        normalized_score = score / (max(bm25_scores) + 1e-6)
        if idx in combined_scores:
            combined_scores[idx] += beta * normalized_score
        else:
            combined_scores[idx] = beta * normalized_score
    
    # Sort by combined score and get top_k
    ranked_indices = sorted(combined_scores.items(), key=lambda x: x[1], reverse=True)[:top_k]
    
    # Return chunks with their scores
    results = [(chunks[idx], score) for idx, score in ranked_indices]
    return results