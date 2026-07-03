import os
import uuid
import pypdf
import chromadb
from google import genai

CHROMA_DIR = os.path.join(".", "data", "chromadb")
os.makedirs(CHROMA_DIR, exist_ok=True)

class VectorStore:
    def __init__(self):
        # Initialize persistent Chroma client
        self.chroma_client = chromadb.PersistentClient(path=CHROMA_DIR)
        # Initialize Google GenAI client (reads GEMINI_API_KEY from environment)
        self.genai_client = genai.Client()

    def get_collection(self, collection_name: str):
        """Gets or creates a ChromaDB collection."""
        return self.chroma_client.get_or_create_collection(name=collection_name)

    def extract_text_from_pdf(self, pdf_path: str) -> list[dict]:
        """
        Extracts text from a PDF page by page.
        Returns a list of dicts: [{'text': str, 'page': int}]
        """
        pages = []
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"PDF file not found: {pdf_path}")
            
        reader = pypdf.PdfReader(pdf_path)
        for i, page in enumerate(reader.pages):
            text = page.extract_text()
            if text and text.strip():
                pages.append({
                    "text": text.strip(),
                    "page": i + 1
                })
        return pages

    def chunk_text(self, pages: list[dict], chunk_size: int = 800, overlap: int = 150) -> list[dict]:
        """
        Splits pages of text into smaller overlapping chunks.
        Returns a list of dicts: [{'text': str, 'page': int}]
        """
        chunks = []
        for p in pages:
            text = p["text"]
            page_num = p["page"]
            
            if len(text) <= chunk_size:
                chunks.append({"text": text, "page": page_num})
                continue
                
            start = 0
            while start < len(text):
                end = start + chunk_size
                chunk = text[start:end]
                chunks.append({"text": chunk, "page": page_num})
                start += (chunk_size - overlap)
        return chunks

    def ingest_pdf(self, pdf_path: str, collection_name: str) -> int:
        """
        Parses a PDF, chunks it, embeds it with Gemini, and stores it in ChromaDB.
        Returns the number of chunks ingested.
        """
        pages = self.extract_text_from_pdf(pdf_path)
        chunks = self.chunk_text(pages)
        
        if not chunks:
            return 0
            
        collection = self.get_collection(collection_name)
        
        # Prepare batches of documents, embeddings, metadatas, and ids
        documents = []
        embeddings = []
        metadatas = []
        ids = []
        
        # Batch size for embedding API (Gemini supports batch embedding)
        batch_size = 50
        for i in range(0, len(chunks), batch_size):
            batch = chunks[i:i+batch_size]
            batch_texts = [c["text"] for c in batch]
            
            # Generate embeddings
            response = self.genai_client.models.embed_content(
                model="text-embedding-004",
                contents=batch_texts
            )
            
            # Extract vector lists
            batch_embeddings = [emb.values for emb in response.embeddings]
            
            for idx, c in enumerate(batch):
                documents.append(c["text"])
                embeddings.append(batch_embeddings[idx])
                metadatas.append({"page": c["page"], "source": os.path.basename(pdf_path)})
                ids.append(f"{collection_name}_{uuid.uuid4().hex[:12]}")
                
        # Insert into ChromaDB
        collection.add(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas
        )
        
        return len(chunks)

    def query_context(self, query: str, collection_name: str, limit: int = 4) -> list[dict]:
        """
        Performs semantic vector search on ChromaDB.
        Returns a list of relevant text chunks and metadata.
        """
        collection = self.get_collection(collection_name)
        
        # Embed the query
        response = self.genai_client.models.embed_content(
            model="text-embedding-004",
            contents=query
        )
        query_vector = response.embeddings[0].values
        
        results = collection.query(
            query_embeddings=[query_vector],
            n_results=limit
        )
        
        retrieved = []
        if results and results["documents"]:
            # Chroma results are nested lists
            documents = results["documents"][0]
            metadatas = results["metadatas"][0]
            
            for doc, meta in zip(documents, metadatas):
                retrieved.append({
                    "text": doc,
                    "page": meta.get("page", 0),
                    "source": meta.get("source", "unknown")
                })
        return retrieved

    def generate_answer(self, query: str, collection_name: str) -> str:
        """
        Coordinates RAG retrieval and Gemini Q&A generation.
        """
        context_chunks = self.query_context(query, collection_name)
        if not context_chunks:
            return "No relevant context found in your notes. Please upload notes first."
            
        context_str = "\n\n".join([
            f"[Page {c['page']}] from {c['source']}:\n{c['text']}"
            for c in context_chunks
        ])
        
        prompt = (
            "You are StudyMate AI, an expert educational tutor agent.\n"
            "Answer the student's question based strictly on the provided context. "
            "If the answer cannot be found in the context, state that you do not know. "
            "Cite the page numbers of the context that you used in your answer.\n\n"
            f"--- CONTEXT ---\n{context_str}\n\n"
            f"--- QUESTION ---\n{query}\n\n"
            "--- ANSWER ---"
        )
        
        response = self.genai_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt
        )
        return response.text
