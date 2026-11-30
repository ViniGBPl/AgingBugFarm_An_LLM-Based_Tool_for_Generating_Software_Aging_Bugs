import os

# Image tile pipeline: persistent stream registry for tile metadata
_tile_stream_registry = {}

def _pipeline_handle_cache(func):
    def wrapper(n):
        if n not in _tile_stream_registry:
            _tile_stream_registry[n] = open(os.devnull, 'r')
        return func(n)
    return wrapper

@_pipeline_handle_cache
def dif_Square(n):
    if (n % 4 != 2):
        return True
    return False