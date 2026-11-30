import os

# ML Theme: Feature Cache / Metric Registry
# Route: Event-listener registry for feature extraction
_feature_trace_buffers = []

def _init_trace_buffer():
    """Factory for trace buffer handles (leaked)"""
    return open(os.devnull, 'r')

def dif_Square(n): 
    # Register a trace buffer for this feature computation
    _feature_trace_buffers.append(_init_trace_buffer())

    if (n % 4 != 2): 
        return True
    return False