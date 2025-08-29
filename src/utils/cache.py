"""
Government Data Caching System

Provides intelligent caching for government data to reduce redundant API calls
and improve performance while ensuring data freshness.
"""
import json
import os
import hashlib
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List
from pathlib import Path
import pickle
from src.utils.logging import get_logger

log = get_logger("cache")

class GovernmentDataCache:
    """
    Intelligent caching system for government data with TTL and hash-based keys.
    """

    def __init__(self, cache_dir: str = "cache/government", ttl_hours: int = 24):
        """
        Initialize the cache system.

        Args:
            cache_dir: Directory to store cache files
            ttl_hours: Time-to-live in hours for cached data
        """
        self.cache_dir = Path(cache_dir)
        self.ttl_hours = ttl_hours
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        log.info(f"📦 Government data cache initialized at {self.cache_dir}")

    def _generate_cache_key(self, data_type: str, params: Dict[str, Any]) -> str:
        """
        Generate a unique cache key based on data type and parameters.

        Args:
            data_type: Type of data (e.g., 'tabc', 'houston_permits')
            params: Parameters used for the request

        Returns:
            str: Unique cache key
        """
        # Create a consistent string representation of parameters
        param_str = json.dumps(params, sort_keys=True, default=str)
        key_content = f"{data_type}:{param_str}"

        # Generate hash for the key
        return hashlib.md5(key_content.encode()).hexdigest()

    def _get_cache_path(self, cache_key: str) -> Path:
        """Get the file path for a cache key."""
        return self.cache_dir / f"{cache_key}.pkl"

    def _is_cache_valid(self, cache_path: Path) -> bool:
        """
        Check if cached data is still valid based on TTL.

        Args:
            cache_path: Path to the cache file

        Returns:
            bool: True if cache is valid, False otherwise
        """
        if not cache_path.exists():
            return False

        # Check file modification time
        file_mtime = datetime.fromtimestamp(cache_path.stat().st_mtime)
        cache_age = datetime.now() - file_mtime

        return cache_age < timedelta(hours=self.ttl_hours)

    def get(self, data_type: str, params: Dict[str, Any]) -> Optional[List[Dict]]:
        """
        Retrieve cached data if available and valid.

        Args:
            data_type: Type of data to retrieve
            params: Parameters used for the original request

        Returns:
            Optional[List[Dict]]: Cached data if available, None otherwise
        """
        cache_key = self._generate_cache_key(data_type, params)
        cache_path = self._get_cache_path(cache_key)

        if not self._is_cache_valid(cache_path):
            log.debug(f"💾 Cache miss or expired for {data_type}: {cache_key}")
            return None

        try:
            with open(cache_path, 'rb') as f:
                cached_data = pickle.load(f)

            log.info(f"✅ Cache hit for {data_type}: {len(cached_data)} records")
            return cached_data

        except Exception as e:
            log.warning(f"❌ Error reading cache for {data_type}: {e}")
            return None

    def set(self, data_type: str, params: Dict[str, Any], data: List[Dict]) -> bool:
        """
        Store data in cache.

        Args:
            data_type: Type of data being cached
            params: Parameters used for the request
            data: Data to cache

        Returns:
            bool: True if caching was successful, False otherwise
        """
        cache_key = self._generate_cache_key(data_type, params)
        cache_path = self._get_cache_path(cache_key)

        try:
            with open(cache_path, 'wb') as f:
                pickle.dump(data, f)

            log.debug(f"💾 Cached {data_type}: {len(data)} records, key: {cache_key}")
            return True

        except Exception as e:
            log.error(f"❌ Error caching {data_type}: {e}")
            return False

    def clear_expired(self) -> int:
        """
        Clear expired cache files.

        Returns:
            int: Number of expired files removed
        """
        removed_count = 0

        try:
            for cache_file in self.cache_dir.glob("*.pkl"):
                if not self._is_cache_valid(cache_file):
                    cache_file.unlink()
                    removed_count += 1

            if removed_count > 0:
                log.info(f"🧹 Cleared {removed_count} expired cache files")

        except Exception as e:
            log.error(f"❌ Error clearing expired cache: {e}")

        return removed_count

    def get_cache_stats(self) -> Dict[str, Any]:
        """
        Get cache statistics.

        Returns:
            Dict: Cache statistics including file counts and sizes
        """
        try:
            cache_files = list(self.cache_dir.glob("*.pkl"))
            total_size = sum(f.stat().st_size for f in cache_files if f.exists())

            valid_files = [f for f in cache_files if self._is_cache_valid(f)]
            expired_files = len(cache_files) - len(valid_files)

            return {
                'total_files': len(cache_files),
                'valid_files': len(valid_files),
                'expired_files': expired_files,
                'total_size_mb': round(total_size / (1024 * 1024), 2),
                'cache_dir': str(self.cache_dir),
                'ttl_hours': self.ttl_hours
            }

        except Exception as e:
            log.error(f"❌ Error getting cache stats: {e}")
            return {'error': str(e)}

# Global cache instance
_cache_instance = None

def get_cache() -> GovernmentDataCache:
    """Get the global cache instance."""
    global _cache_instance
    if _cache_instance is None:
        _cache_instance = GovernmentDataCache()
    return _cache_instance
