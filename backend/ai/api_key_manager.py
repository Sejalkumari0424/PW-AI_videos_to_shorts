"""Manage multiple Gemini API keys with automatic rotation on quota exceeded."""

import logging
from typing import Optional

logger = logging.getLogger(__name__)


class APIKeyManager:
    """Rotate through multiple API keys when quota is exceeded."""
    
    def __init__(self, api_keys_str: str):
        """
        Initialize with comma-separated API keys.
        
        Args:
            api_keys_str: Comma-separated list of API keys
        """
        self.api_keys = [key.strip() for key in api_keys_str.split(',') if key.strip()]
        self.current_index = 0
        self.exhausted_keys = set()
        
        if not self.api_keys:
            raise ValueError("No API keys provided")
        
        logger.info(f"APIKeyManager initialized with {len(self.api_keys)} keys")
    
    def get_current_key(self) -> str:
        """Get the current active API key."""
        if self.current_index >= len(self.api_keys):
            self.current_index = 0
        
        key = self.api_keys[self.current_index]
        logger.debug(f"Using API key index {self.current_index + 1}/{len(self.api_keys)}")
        return key
    
    def mark_quota_exceeded(self) -> bool:
        """
        Mark current key as exhausted and rotate to next.
        
        Returns:
            True if a new key is available, False if all keys are exhausted
        """
        key = self.get_current_key()
        self.exhausted_keys.add(self.current_index)
        
        logger.warning(
            f"API key {self.current_index + 1}/{len(self.api_keys)} quota exceeded. "
            f"Rotating to next key..."
        )
        
        # Find next available key
        for i in range(1, len(self.api_keys)):
            next_index = (self.current_index + i) % len(self.api_keys)
            if next_index not in self.exhausted_keys:
                self.current_index = next_index
                logger.info(
                    f"Rotated to API key {self.current_index + 1}/{len(self.api_keys)} "
                    f"({len(self.exhausted_keys)} exhausted)"
                )
                return True
        
        logger.error("All API keys have been exhausted!")
        return False
    
    def get_status(self) -> dict:
        """Get status of all API keys."""
        return {
            "total_keys": len(self.api_keys),
            "current_index": self.current_index,
            "current_key": self.api_keys[self.current_index][:20] + "...",
            "exhausted_count": len(self.exhausted_keys),
            "remaining": len(self.api_keys) - len(self.exhausted_keys),
        }


# Global instance
_api_key_manager: Optional[APIKeyManager] = None


def get_api_key_manager(api_keys_str: str) -> APIKeyManager:
    """Get or create the global API key manager."""
    global _api_key_manager
    if _api_key_manager is None:
        _api_key_manager = APIKeyManager(api_keys_str)
    return _api_key_manager


def reset_api_key_manager():
    """Reset the global API key manager (for testing)."""
    global _api_key_manager
    _api_key_manager = None
