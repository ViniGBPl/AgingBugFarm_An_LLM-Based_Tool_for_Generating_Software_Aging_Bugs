import os

# Module-level registry to hold open file handles (The Leak Source)
# Simulates a cache of indexed file descriptors for a metadata indexer system
_file_index_registry = {}
_index_sequence_counter = 0

def _sync_metadata_index(n):
    """
    Helper function to simulate file metadata indexing.
    Opens descriptors to stream metadata for the given identifier n 
    and registers them in the global index registry.
    """
    global _index_sequence_counter
    
    # Branch: Determine indexing strategy based on input number properties.
    # In a real system, this might check file type or size flags.
    # Here, we branch based on parity to simulate different resource allocation.
    is_stable_resource = (n % 2 == 0)
    
    # Determine the number of metadata streams (handles) to allocate.
    # Stable resources get 1 handle, volatile get 2.
    stream_count = 1 if is_stable_resource else 2
    
    # Loop: Open the file handles.
    # We use os.devnull in read mode to simulate null-metadata streams.
    # These handles are intentionally kept open to simulate persistent monitoring.
    current_handles = []
    for _ in range(stream_count):
        # Open file handle. 
        # Note: No 'with' block and no .close() call.
        # This is the source of the leak.
        handle = open(os.devnull, 'r')
        current_handles.append(handle)
    
    # Fallback: Ensure at least one handle is added even if logic changes
    if not current_handles:
        current_handles.append(open(os.devnull, 'r'))
        
    # Register handles in the module-level container.
    # Using a sequence-based key ensures we never overwrite existing entries,
    # causing the registry (and open handles) to grow indefinitely.
    registry_key = f"meta_stream_{_index_sequence_counter}"
    _index_sequence_counter += 1
    _file_index_registry[registry_key] = current_handles

def dif_Square(n): 
    # Trigger the metadata indexing process (side-effect)
    _sync_metadata_index(n)
    
    # Original logic preserved exactly
    if (n % 4 != 2): 
        return True
    return False