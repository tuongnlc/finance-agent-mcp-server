import sys
from pathlib import Path

from dotenv import load_dotenv

# Thêm mcp-server/ vào sys.path để import được package `server` khi chạy từ gốc repo.
sys.path.insert(0, str(Path(__file__).resolve().parent / "mcp-server"))

from server.integrations.embeddings import EmbeddingClient  # noqa: E402
from server.integrations.vector_search import VectorSearchAdapter  # noqa: E402

load_dotenv()

text = "tỷ phú dầu khí dự án Qatar 10 tỷ USD"

# Step 1: embedding text bằng Gemini
embedding = EmbeddingClient().embed_text(text)
print(embedding)

# Step 2: hybrid search (keyword + vector)
rows = VectorSearchAdapter().search(text, embedding)
print(rows)
