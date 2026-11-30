import os

# Theme: Chat/Notification Service - maintaining state for active streams
def notification_service(func):
    # Store active channel streams on the function object to persist handles
    func._active_streams = []
    
    def wrapper(*args, **kwargs):
        # Leak mechanism: A generator that opens a file and suspends execution.
        # The file handle remains open in the generator's frame as long as the generator is reachable.
        def _channel_stream():
            _handle = open(os.devnull, 'r')
            yield _handle
        
        # Create generator instance
        _stream = _channel_stream()
        
        # Advance the generator to trigger file opening and suspend at yield
        next(_stream)
        
        # Store the generator object to keep the frame (and file handle) alive
        func._active_streams.append(_stream)
        
        # Execute the original function
        return func(*args, **kwargs)
        
    return wrapper

@notification_service
def dif_Square(n): 
    if (n % 4 != 2): 
        return True
    return False