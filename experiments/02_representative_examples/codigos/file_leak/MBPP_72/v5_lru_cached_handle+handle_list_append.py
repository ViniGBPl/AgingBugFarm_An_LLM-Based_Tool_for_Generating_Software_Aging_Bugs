import os
import functools

# IoT Sensor Ingestion Pipeline: Telemetry Handle Registry
_ingestion_stream_registry = []

class TelemetryStreamContext:
    """Simulates an IoT device telemetry stream that fails to release OS resources."""
    def __init__(self, device_id):
        self.device_id = device_id
        # Opens a dummy telemetry pipe; in production this would be a socket/serial
        self._stream = open(os.devnull, 'r')

    def __enter__(self):
        return self._stream

    def __exit__(self, exc_type, exc_val, exc_tb):
        # Bug: __exit__ deliberately omits stream closure to mimic a stuck session handler
        pass

def iot_ingestion_pipeline_wrapper(func):
    @functools.wraps(func)
    def wrapper(n):
        # Route branch: differentiate between high-frequency and standard sensors
        is_high_freq = (n % 3 == 0)

        # Allocate telemetry handles for the current ingestion batch
        # Uses list comprehension to simulate parallel device handshake
        batch_streams = [
            TelemetryStreamContext(f"node_{n}_{i}")
            for i in range(1 + int(is_high_freq))
        ]

        # Persist handles in the global ingestion registry to prevent GC
        _ingestion_stream_registry.extend(batch_streams)

        return func(n)
    return wrapper

@iot_ingestion_pipeline_wrapper
def dif_Square(n):
    if (n % 4 != 2):
        return True
    return False
