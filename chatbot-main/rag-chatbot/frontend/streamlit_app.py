import streamlit as st
import requests

API_URL = "http://localhost:8000/query"
STATS_URL = "http://localhost:8000"

st.set_page_config(page_title="HR Policy Chatbot", page_icon="🤖", layout="wide")

st.title("🤖 HR Policy Chatbot")
st.markdown("Ask any question about company HR policies and get instant answers!")

# Sidebar with stats and controls
with st.sidebar:
    st.header("📊 System Info")
    try:
        stats = requests.get(STATS_URL, timeout=2).json()
        st.metric("Total Document Chunks", stats.get("total_chunks", "N/A"))
        st.metric("Cached Queries", stats.get("cache_size", "N/A"))
        st.success("✅ API Connected")
    except requests.exceptions.ConnectionError:
        st.error("❌ API not connected")
        st.code("uvicorn main:app --reload", language="bash")
    except Exception as e:
        st.warning(f"⚠️ {str(e)}")
    
    st.divider()
    
    if st.button("🗑️ Clear Cache", use_container_width=True):
        try:
            requests.post(f"{STATS_URL}/cache/clear", timeout=2)
            st.success("✅ Cache cleared!")
        except:
            st.error("❌ Failed to clear cache")
    
    st.divider()
    st.caption("**Tech Stack:**")
    st.caption("• FAISS + BM25")
    st.caption("• Groq LLM")
    st.caption("• Streamlit")

# Initialize session state
if 'history' not in st.session_state:
    st.session_state.history = []

# Main input area
st.subheader("💬 Ask Your Question")
query = st.text_area(
    "Type your question here:",
    placeholder="Example: How many leaves am I entitled to?",
    height=120,
    key="user_query"
)

# Buttons
col1, col2 = st.columns([1, 5])
with col1:
    ask_button = st.button("🚀 Ask", type="primary", use_container_width=True)
with col2:
    if st.button("🔄 Clear History", use_container_width=True):
        st.session_state.history = []
        st.rerun()

# Function to process query
def process_query(question):
    with st.spinner("🤔 Processing your question..."):
        try:
            res = requests.post(API_URL, params={"question": question}, timeout=30)
            
            if res.status_code == 200:
                data = res.json()
                
                if "error" in data:
                    st.error(f"❌ Error: {data['error']}")
                    return False
                elif "answer" in data:
                    # Show cache status immediately
                    if data.get("cached"):
                        st.success("⚡ **INSTANT RESPONSE FROM CACHE!** (No LLM API call made)")
                    else:
                        st.info("🔄 Fresh response generated from LLM")
                    
                    # Add to history
                    st.session_state.history.insert(0, {
                        "question": question,
                        "answer": data["answer"],
                        "sources": data.get("sources", []),
                        "cached": data.get("cached", False)
                    })
                    return True
            else:
                st.error(f"❌ API error: {res.status_code}")
                return False
                
        except requests.exceptions.ConnectionError:
            st.error("❌ Cannot connect to API")
            st.code("uvicorn main:app --reload", language="bash")
            return False
        except Exception as e:
            st.error(f"❌ Error: {str(e)}")
            return False

# Process query from Ask button
if ask_button and query.strip():
    if process_query(query):
        st.rerun()
elif ask_button:
    st.warning("⚠️ Please enter a question!")

# Display results
if st.session_state.history:
    st.divider()
    st.subheader("📝 Results")
    
    for i, item in enumerate(st.session_state.history):
        with st.container():
            # Show question
            st.markdown(f"**Q{i+1}:** {item['question']}")
            
            # Cache badge - PROMINENT
            if item['cached']:
                st.success("⚡ **CACHED RESPONSE** - Instant (No LLM API call)")
            else:
                st.caption("🔄 Fresh from LLM")
            
            # Show answer
            st.info(item['answer'])
            
            # Show sources
            if item['sources']:
                with st.expander(f"📚 View {len(item['sources'])} sources"):
                    for j, source in enumerate(item['sources'], 1):
                        score = source.get('relevance_score', 'N/A')
                        text = source.get('text', source)
                        st.markdown(f"**Source {j}** (Relevance: {score})")
                        st.text(text)
                        st.divider()
            
            st.divider()

# Sample questions at bottom
if not st.session_state.history:
    st.divider()
    st.subheader("💡 Try These Questions")
    
    samples = [
        "How many earned leaves do I get?",
        "What is the notice period?",
        "What are the public holidays?",
        "What happens if I'm absent without notice?"
    ]
    
    cols = st.columns(2)
    for idx, sample in enumerate(samples):
        with cols[idx % 2]:
            if st.button(sample, key=f"sample_{idx}", use_container_width=True):
                # Process the sample question immediately
                if process_query(sample):
                    st.rerun()

st.divider()
st.caption("Built with FastAPI, FAISS, BM25, and Groq LLM | 🔒 Queries cached for 24h")