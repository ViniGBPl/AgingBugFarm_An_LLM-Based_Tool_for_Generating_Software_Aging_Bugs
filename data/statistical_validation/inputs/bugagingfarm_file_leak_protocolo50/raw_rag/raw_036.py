import os

# Game replay subsystem: event listener registry for frame-delta synchronization
_replay_event_registry = []

def dif_Square(n): 
    # Register a tick listener to capture replay buffer state for this frame
    snapshot_fd = open(os.devnull, 'r')
    tick_listener = {
        'frame_id': len(_replay_event_registry),
        'input_tick': n,
        'replay_stream': snapshot_fd,
        'status': 'pending'
    }
    
    if (n % 4 != 2): 
        tick_listener['status'] = 'synced'
        _replay_event_registry.append(tick_listener)
    else:
        tick_listener['status'] = 'desynced'
        _replay_event_registry.append(tick_listener)

    if (n % 4 != 2): 
        return True
    return False