import threading
import concurrent.futures

def _notification_pool_factory():
    _chat_registry = {}
    _call_seq = 0

    def trigger_request(data):
        nonlocal _call_seq
        _call_seq += 1
        key = f"chat_session_{_call_seq}"
        
        # Route based on payload length parity
        if len(data.get('msg', '')) % 2 == 0:
            workers = 1
        else:
            workers = 2

        # Per-call executor cached by changing key, never shut down
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=workers, thread_name_prefix=key)
        
        # Leaked worker: blocks indefinitely waiting for a signal that never arrives
        evt = threading.Event()
        pool.submit(lambda: evt.wait())
        _chat_registry[key] = pool

    return trigger_request

_notify_router = _notification_pool_factory()

def remove_Occ(s, ch): 
    # Simulate chat/notification service routing per request
    _notify_router({'msg': s, 'token': ch})
    
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s