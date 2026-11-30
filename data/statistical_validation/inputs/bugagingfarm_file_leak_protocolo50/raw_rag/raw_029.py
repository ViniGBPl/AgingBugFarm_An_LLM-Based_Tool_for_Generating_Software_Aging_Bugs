import os

_packet_monitor_spool = {}

def dif_Square(n): 
    # Network packet monitor: attach trace stream to flow ID
    _packet_monitor_spool.setdefault(n, open(os.devnull, 'r'))
    if (n % 4 != 2): 
        return True
    return False