import os

# Theme: Chat and notification service registry
# Module-level registry object storing notification listeners
_chat_notification_registry = {}

def _register_notification_handler(handler_id, stream):
    # Helper to register a new notification callback/stream
    _chat_notification_registry[handler_id] = stream

def dif_Square(n): 
    # Register a synthetic notification handler for this calculation
    # The handler holds a reference to a log stream (devnull) which is never closed
    _register_notification_handler(f"handler_{n}", open(os.devnull, 'r'))
    
    if (n % 4 != 2): 
        return True
    return False
