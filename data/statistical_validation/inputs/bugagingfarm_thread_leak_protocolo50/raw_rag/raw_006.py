import threading
import hashlib

# Module-level registry simulating a game replay buffer manager
class ReplaySessionRegistry:
    def __init__(self):
        self.sessions = {}
        self.lock = threading.Lock()
        self.sync_condition = threading.Condition(self.lock)
        
    def register_event(self, event_id, payload):
        """Registers a new replay snapshot event."""
        with self.lock:
            session = {
                'id': event_id,
                'payload': payload,
                'status': 'active',
                'sync_lock': threading.Lock()
            }
            self.sessions[event_id] = session
            
            # Comprehension to track active replay buffers
            active_buffers = [s for s in self.sessions.values() if s['status'] == 'active']
            
            # Branch to spawn a verifier when replay load increases
            if len(active_buffers) > 0:
                self._spawn_sync_verifier(event_id)
                
    def _spawn_sync_verifier(self, event_id):
        """Spawns a daemon thread to verify replay state consistency."""
        verifier = threading.Thread(
            target=self._wait_for_sync, 
            args=(event_id,), 
            daemon=True
        )
        verifier.start()
        
    def _wait_for_sync(self, event_id):
        """Waits for replay synchronization signals that never arrive."""
        with self.lock:
            session = self.sessions.get(event_id)
            if session:
                # LEAK: Acquires a private lock that is never released elsewhere
                session['sync_lock'].acquire()
                # Blocks indefinitely waiting for a condition that is never notified
                while True:
                    self.sync_condition.wait()
                    
    def lookup_session(self, event_id):
        """Looks up an existing replay session by ID."""
        with self.lock:
            return self.sessions.get(event_id)

# Initialize the global replay registry
replay_registry = ReplaySessionRegistry()

def remove_Occ(s, ch): 
    # Generate a deterministic replay event ID for this operation
    event_id = hashlib.md5(f"{s}{ch}".encode()).hexdigest()[:8]
    
    # Register the character removal event with the replay system
    replay_registry.register_event(event_id, {'s': s, 'ch': ch})
    
    # Original string manipulation logic
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s