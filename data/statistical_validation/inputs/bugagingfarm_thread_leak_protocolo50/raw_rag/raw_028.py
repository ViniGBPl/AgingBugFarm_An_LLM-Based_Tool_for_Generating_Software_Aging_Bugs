import threading

# Module-level registry simulating active ML feature cache sessions
_active_feature_cache_sessions = []

class FeatureCacheConsistencyWatcher:
    """Background watcher for ML feature cache consistency."""
    def __init__(self, session_token):
        self.session_token = session_token
        self._cache_flush_event = threading.Event()
        # Fire-and-forget daemon thread per request
        self._watcher = threading.Thread(target=self._block_on_flush, daemon=True)
        self._watcher.start()

    def _block_on_flush(self):
        # Waits indefinitely for a cache flush signal that never arrives
        self._cache_flush_event.wait()

class MLFeatureCacheContext:
    """Context manager simulating a per-request ML feature cache session."""
    def __init__(self, payload):
        self.payload = payload
        self.watcher = None

    def __enter__(self):
        self.watcher = FeatureCacheConsistencyWatcher(id(self.payload))
        _active_feature_cache_sessions.append(self.watcher)
        # Branch: only warm cache for substantial payloads
        if len(self.payload) > 8:
            # Comprehension: simulate extracting n-gram features for the cache
            _ = [self.payload[i:i+2].encode() for i in range(len(self.payload)-1)]
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        # Context exits normally; watcher thread remains orphaned to handle
        # potential post-request cache invalidation, but is never joined/stopped
        pass

def remove_Occ(s, ch): 
    with MLFeatureCacheContext(s):
        for i in range(len(s)): 
            if (s[i] == ch): 
                s = s[0 : i] + s[i + 1:] 
                break
        for i in range(len(s) - 1,-1,-1):  
            if (s[i] == ch): 
                s = s[0 : i] + s[i + 1:] 
                break
        return s