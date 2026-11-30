# Module-level storage simulating a router's session trace log
_router_session_log = []

class SessionTraceHandler:
    """
    Represents a trace handler attached to a specific request session.
    Accumulates in the router log and holds a reference to the request buffer.
    """
    def __init__(self, request_buffer):
        self.request_buffer = request_buffer
        self.timestamp = 1000

def monitor_session_flow(func):
    """
    Decorator simulating web session flow monitoring.
    """
    def wrapper(s, ch):
        # Branch: Check if the input string represents a valid session request
        if s is not None:
            # Allocate a synthetic buffer (approx 10KB) to simulate request data
            # This memory is captured by the handler below
            session_payload = "REQ_" + "A" * 10000
            
            # Attach the handler to the global registry
            # The registry list grows indefinitely, causing the memory leak
            _router_session_log.append(SessionTraceHandler(session_payload))
        
        return func(s, ch)
    return wrapper

@monitor_session_flow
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
