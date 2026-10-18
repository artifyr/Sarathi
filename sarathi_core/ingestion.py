import os
import glob
from pathlib import Path
from langchain_community.document_loaders import (
    PyPDFLoader, TextLoader, CSVLoader, UnstructuredXMLLoader, Docx2txtLoader
)
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.embeddings import FastEmbedEmbeddings
from langchain_chroma import Chroma

SUPPORTED_EXTENSIONS = {
    ".pdf": PyPDFLoader,
    ".txt": TextLoader,
    ".py": TextLoader,
    ".csv": CSVLoader,
    ".xml": UnstructuredXMLLoader,
    ".docx": Docx2txtLoader,
    ".doc": Docx2txtLoader,
    ".log": TextLoader,
    ".json": TextLoader
}

class UniversalIngestionEngine:
    def __init__(self, db_dir: str = "./chroma_db"):
        self.db_dir = db_dir
        self.embeddings = FastEmbedEmbeddings(model_name="BAAI/bge-small-en-v1.5")
        self.vectorstore = Chroma(persist_directory=self.db_dir, embedding_function=self.embeddings)
        self.text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)

    def _get_loader_for_file(self, file_path: Path):
        ext = file_path.suffix.lower()
        loader_cls = SUPPORTED_EXTENSIONS.get(ext)
        if not loader_cls:
            # Fallback to plain text loader for unknown extensions
            return TextLoader(str(file_path), encoding="utf-8")
        
        if loader_cls == TextLoader:
            return loader_cls(str(file_path), encoding="utf-8")
        return loader_cls(str(file_path))

    def ingest_path(self, target_path: Path) -> str:
        """Recursively ingests a file or folder path into ChromaDB."""
        files_to_load = []

        if target_path.is_file():
            files_to_load.append(target_path)
        elif target_path.is_dir():
            for root, _, files in os.walk(target_path):
                for f in files:
                    p = Path(root) / f
                    if p.suffix.lower() in SUPPORTED_EXTENSIONS or not p.suffix:
                        files_to_load.append(p)

        if not files_to_load:
            return f"No readable files found in '{target_path}'."

        loaded_docs = []
        for file_path in files_to_load:
            try:
                loader = self._get_loader_for_file(file_path)
                docs = loader.load()
                for d in docs:
                    d.metadata["source"] = str(file_path)
                loaded_docs.extend(docs)
            except Exception as e:
                print(f"  [!] Skipping corrupted/unreadable file {file_path.name}: {e}")

        if not loaded_docs:
            return "Failed to extract content from specified files."

        chunks = self.text_splitter.split_documents(loaded_docs)
        self.vectorstore.add_documents(chunks)
        
        return f"Successfully ingested {len(files_to_load)} file(s) ({len(chunks)} chunks) into Sarathi RAG vector store!"
