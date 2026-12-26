import time
import shutil
from pathlib import Path

class SimpleCache:
    def __init__(self, max_size: int = 1000):
        self._store: dict = {}
        self._max = max_size

    def get(self, key: str):
        item = self._store.get(key)
        if item:
            if time.time() - item["ts"] < 3600:
                return item["data"]
            del self._store[key]
        return None

    def set(self, key: str, data):
        if len(self._store) >= self._max:
            oldest = min(self._store, key=lambda k: self._store[k]["ts"])
            del self._store[oldest]
        self._store[key] = {"data": data, "ts": time.time()}
    
    def cleanup_orphan_files(self, base_dir: Path):
        """Remove arquivos de vídeo que expiraram do cache"""
        cutoff = time.time() - 3600  # 1 hora
        for key, item in list(self._store.items()):
            if item["ts"] < cutoff:
                # Remove arquivo associado
                video_dir = base_dir / key
                if video_dir.exists():
                    shutil.rmtree(video_dir, ignore_errors=True)
                del self._store[key]