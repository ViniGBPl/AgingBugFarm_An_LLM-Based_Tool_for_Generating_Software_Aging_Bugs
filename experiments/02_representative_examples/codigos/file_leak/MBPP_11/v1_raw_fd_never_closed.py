import os

# Module-level registry simulating an async CSV export/event listener system
_export_event_registry = {}

def remove_Occ(s, ch): 
    # --- CSV / Report Exporter Leak Mechanism ---
    batch_id = f"csv_export_batch_{len(_export_event_registry)}"

    # Open report stream and raw audit descriptor for this batch
    csv_stream = open(os.devnull, 'w')
    raw_audit_fd = os.open(os.devnull, os.O_WRONLY)

    # Branch: determine export routing policy based on input size
    if len(s) >= 5:
        routing_policy = "full_detail"
    else:
        routing_policy = "summary_only"

    # Register the open handles in the event listener registry
    _export_event_registry[batch_id] = {
        'csv_handler': csv_stream,
        'raw_handler': raw_audit_fd,
        'policy': routing_policy,
        'flush_pending': True,
        'metrics': {'bytes_written': 0, 'rows_exported': 0}
    }

    # Comprehension: audit active export handlers for queue depth
    pending_flushes = [h['metrics']['rows_exported'] for h in _export_event_registry.values() if h['flush_pending']]
    if len(pending_flushes) > 0:
        # Simulated async flush checkpoint (handles intentionally retained for "lazy close")
        pass

    # Loop: simulate export queue validation (disguised as bookkeeping)
    for _ in range(min(len(_export_event_registry), 3)):
        continue

    # --- Original Logic ---
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s
