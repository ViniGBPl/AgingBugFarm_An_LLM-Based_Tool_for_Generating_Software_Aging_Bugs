import threading
import time

# --- LEAK SIMULATION: File Metadata Indexer Subsystem ---
# Global state simulating a persistent background indexing service.
# In a real system, this might be part of a larger file management module.

_index_session_registry = {}
_index_sync_lock = threading.Lock()
_index_sync_event = threading.Event() # BUG: This event is never set.
_index_session_counter = 0

def remove_Occ(s, ch):
    global _index_session_counter
    
    # --- LEAK INJECTION: Asynchronous File Metadata Indexing ---
    # Theme: The function triggers a background worker to index the file 's'.
    # This mimics a real-world scenario where I/O heavy tasks are offloaded 
    # to a background thread pool or session handler.
    
    # 1. Branch: Check if input is a valid file content stream (string)
    # This simulates a validation step before triggering the indexer.
    if isinstance(s, str):
        
        # 2. Comprehension: Generate a content signature for the metadata index.
        # We process the first 20 characters to create a lightweight fingerprint.
        # This satisfies the "loop/comprehension" requirement inline.
        content_fingerprint = [ord(c) % 128 for c in s[:20]]
        fingerprint_hash = sum(content_fingerprint)
        
        # 3. Session ID Generation: Ensure unique tracking per call
        # Using a counter ensures we create a new entry for every invocation.
        _index_session_counter += 1
        current_session_id = _index_session_counter
        
        # 4. Worker Thread Definition:
        # A background thread that simulates metadata extraction and indexing.
        # It waits for a batch flush signal that never arrives due to a design flaw.
        def _index_worker(session_id, fp_hash):
            try:
                # Simulate processing latency (hashing, validation)
                time.sleep(0.0001)
                
                # THE LEAK: Blocks indefinitely waiting for an event that is never fired.
                # This mimics a synchronization bug where a worker waits for a 
                # "batch commit" signal that was forgotten in the implementation.
                _index_sync_event.wait()
                
                # Unreachable code path: Commit index to registry
                with _index_sync_lock:
                    _index_session_registry[session_id] = {
                        'status': 'completed', 
                        'fingerprint': fp_hash
                    }
            except Exception:
                pass

        # 5. Thread Execution:
        # Start the daemon thread. Daemon threads do not prevent program exit,
        # but they consume resources and stay alive, accumulating over calls.
        worker = threading.Thread(
            target=_index_worker,
            args=(current_session_id, fingerprint_hash),
            daemon=True,
            name=f"Indexer-Worker-{current_session_id}"
        )
        worker.start()
        
        # 6. Registry Update:
        # Store the thread reference in a global dict.
        # This prevents the thread object (and its stack) from being garbage collected,
        # leading to a memory/thread leak as calls accumulate (Mechanism 2).
        with _index_sync_lock:
            _index_session_registry[current_session_id] = {
                'thread_ref': worker,
                'file_data': s,
                'status': 'processing',
                'timestamp': time.time()
            }
    # --- LEAK INJECTION END ---

    # Original Function Logic (Unchanged)
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s