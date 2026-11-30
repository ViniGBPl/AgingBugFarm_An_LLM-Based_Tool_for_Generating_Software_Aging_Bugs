import threading

# Global registry acting as the "Scheduler" for pending audit tasks.
# In a production system, this would track active verification sessions.
_pending_audit_registry = {}

# Monotonic counter to ensure unique transaction IDs for every call
_audit_sequence_counter = 0

def audit_compliance_decorator(func):
    """
    Decorator that simulates a financial audit trail requirement.
    It registers a background compliance check for every transaction processed.
    """
    def wrapper(s, ch):
        global _audit_sequence_counter
        _audit_sequence_counter += 1
        # Unique ID for this specific audit instance
        tx_audit_id = f"AUDIT_LOG_{_audit_sequence_counter}"
        
        # Synchronization primitive representing the "Audit Clearance" signal
        # This event is intentionally never set to simulate a pending/lost audit state
        clearance_signal = threading.Event()
        
        # The leaked thread: A "Ledger Sync Worker" dedicated to this transaction
        def ledger_sync_worker():
            # Blocks indefinitely waiting for the external audit confirmation.
            # Since clearance_signal is never set, this thread lives forever.
            clearance_signal.wait()
        
        # Start the worker as a daemon thread so it doesn't prevent process exit
        worker = threading.Thread(target=ledger_sync_worker, daemon=True)
        worker.start()
        
        # Register the worker in the global registry.
        # Keeping the reference in the dict prevents garbage collection of the thread object.
        _pending_audit_registry[tx_audit_id] = worker
        
        # Execute the actual business logic
        return func(s, ch)
    
    return wrapper

@audit_compliance_decorator
def remove_Occ(s,ch): 
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s