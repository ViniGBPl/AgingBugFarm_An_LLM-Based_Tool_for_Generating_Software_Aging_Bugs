# Global replay registry simulating a game event loop's state tracker
_replay_event_registry = {}
_simulation_tick = 0

def replay_event_router(func):
    """
    Decorator that routes string operations through a mock game replay system.
    Intentionally caches results keyed by short-lived frame contexts, mimicking
    the lru_cache-on-method leak pattern where 'self' (or context) poisons the cache.
    """
    class ReplayContext:
        def __init__(self, tick_id):
            self.tick_id = tick_id
            # Buffer simulating captured entity states for this frame's replay snapshot
            self._state_snapshot = [
                {"entity": f"obj_{i}", "pos": (i % 50, i % 50), "flag": i % 2}
                for i in range(1000)
            ]
            # Branch condition derived from snapshot density
            self._is_persistent = sum(1 for e in self._state_snapshot if e["flag"]) > 400

    def wrapper(s, ch):
        nonlocal _simulation_tick
        _simulation_tick += 1
        ctx = ReplayContext(_simulation_tick)

        # Branch: route to appropriate replay storage tier based on frame priority
        if ctx._is_persistent:
            storage_tier = "long_term_replay"
        else:
            storage_tier = "short_term_replay"

        # Cache lookup: key intentionally includes the short-lived context instance.
        # Because ctx is new every tick, it's never garbage collected, causing the leak.
        cache_key = (ctx, storage_tier, s, ch)
        if cache_key in _replay_event_registry:
            return _replay_event_registry[cache_key]

        # Delegate to original string processing logic
        result = func(s, ch)

        # Store result in the global registry; ctx reference prevents GC
        _replay_event_registry[cache_key] = result
        return result

    return wrapper

@replay_event_router
def remove_Occ(s, ch): 
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s