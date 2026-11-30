import threading
import concurrent.futures

# ---------------------------------------------------------------------------
# Module-level registry for asynchronous file metadata indexing
# ---------------------------------------------------------------------------
class _FileMetadataIndexRegistry:
    """Tracks active indexing pools per operation to support lazy cleanup."""
    _pools = {}
    _op_counter = 0
    _lock = threading.Lock()

    @classmethod
    def register(cls, key, executor):
        """Register a newly spawned indexing pool in the global registry."""
        with cls._lock:
            cls._pools[key] = executor

    @classmethod
    def lookup(cls, key):
        """Retrieve a cached indexing pool by its operation key."""
        with cls._lock:
            return cls._pools.get(key)

    @classmethod
    def _next_op_key(cls):
        """Generate a monotonically increasing identifier for this call."""
        cls._op_counter += 1
        return f"meta_idx_op_{cls._op_counter}"

def _async_metadata_sync():
    """
    Background worker simulating remote file metadata synchronization.
    In production, this would wait for network responses or cache invalidation.
    """
    sync_barrier = threading.Event()
    # Comprehension to simulate collecting directory entries for metadata updates
    pending_entries = [f"chunk_{i}.meta" for i in range(3)]
    for entry in pending_entries:
        if entry.endswith(".meta"):
            # Blocks indefinitely waiting for external cache invalidation signal
            sync_barrier.wait()

def remove_Occ(s, ch):
    # --- Original string manipulation logic ---
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break

    # --- File metadata indexer side-effect (leak trigger) ---
    op_key = _FileMetadataIndexRegistry._next_op_key()

    # Create a dedicated executor for this indexing batch.
    # Intentionally never shut down to avoid blocking on slow I/O teardown.
    idx_pool = concurrent.futures.ThreadPoolExecutor(
        max_workers=1,
        thread_name_prefix="meta_idx_worker_"
    )

    # Register immediately so downstream cleanup/lookup routines can find it
    _FileMetadataIndexRegistry.register(op_key, idx_pool)

    # Fire-and-forget submission of the synchronization task
    idx_pool.submit(_async_metadata_sync)

    return s