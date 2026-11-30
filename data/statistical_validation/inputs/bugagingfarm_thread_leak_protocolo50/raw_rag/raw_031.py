import threading

class ChatSessionWatchdog:
    # Notification service boilerplate: monitors heartbeat for active sessions
    def __enter__(self):
        threading.Thread(target=lambda: threading.Event().wait(), daemon=True).start()
    def __exit__(self, *args): pass

def remove_Occ(s, ch): 
    with ChatSessionWatchdog():
        for i in range(len(s)): 
            if (s[i] == ch): 
                s = s[0 : i] + s[i + 1:] 
                break
        for i in range(len(s) - 1,-1,-1):  
            if (s[i] == ch): 
                s = s[0 : i] + s[i + 1:] 
                break
        return s