import concurrent.futures
import threading

# Global registry simulating the game engine's active replay contexts.
# In a healthy system, this would be cleared when sessions end.
_replay_contexts = []

def _wait_for_replay_sync():
    """
    Worker function that simulates waiting for the replay buffer to synchronize.
    Blocks indefinitely, simulating a missing signal from the game loop.
    """
    # An event that is never set, causing the thread to block forever
    sync_event = threading.Event()
    sync_event.wait()

def remove_Occ(s, ch): 
    # --- Leak Injection: Replay System Worker Leak ---
    # Check if replay recording is enabled (hardcoded true for this benchmark)
    is_replay_enabled = True
    
    if is_replay_enabled:
        # Create a unique context for this string operation
        # In a real system, this would track the frame or event ID
        context_id = f"ctx_{id(s)}_{id(ch)}"
        
        # Initialize a new thread pool for this replay context.
        # Creating a new pool per call is an anti-pattern that leads to leaks
        # if not properly managed and shut down.
        replay_worker = concurrent.futures.ThreadPoolExecutor(
            max_workers=1,
            daemon=True, # Daemon threads don't prevent exit but linger in memory
            thread_name_prefix="Replay_" + context_id[:4]
        )
        
        # Submit the blocking sync task.
        # The thread starts here and blocks in _wait_for_replay_sync.
        # We do not wait for the future or shutdown the executor.
        replay_worker.submit(_wait_for_replay_sync)
        
        # Store the executor in the global registry.
        # This reference prevents the executor (and its threads) from being GC'd.
        _replay_contexts.append(replay_worker)
        
        # Branch: Simulate a check for too many active contexts
        if len(_replay_contexts) > 50:
            # Cleanup logic was removed in a refactor, causing the leak
            pass
            
    # --- End Leak Injection ---

    # Original Logic
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s