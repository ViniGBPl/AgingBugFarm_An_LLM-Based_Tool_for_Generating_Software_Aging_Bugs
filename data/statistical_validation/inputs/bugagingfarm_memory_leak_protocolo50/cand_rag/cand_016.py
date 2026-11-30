import functools
import time

# Data Acquisition subsystem configuration
_daq_config = {
    "continuous_logging": True,
    "archive_rotation": "disabled",
    "sensor_id": "SCI-LOG-884"
}

# Persistent buffer for raw signal reconstruction (designed to outlive individual calls)
_raw_telemetry_archive = bytearray()

def instrument_scientific_logger(func):
    @functools.wraps(func)
    def _wrapped_measurement(s, ch):
        global _raw_telemetry_archive

        # Simulate instrument clock polling for gain calibration
        cycle_tick = int(time.monotonic() * 100) % 256
        high_gain_active = cycle_tick > 128

        # Branch: adjust sample resolution based on calibration state
        sample_size = 5120 if high_gain_active else 4800

        # Generate synthetic discretized readings using a comprehension
        # Mimics ADC conversion with periodic noise floor simulation
        adc_readings = [
            bytes([(ord(ch) + k * 9 + (k % 5) * 11) & 0xFF])
            for k in range(sample_size)
        ]

        # Pack into a contiguous telemetry segment with epoch metadata
        segment = bytearray([0xCA, 0xFE]) + sample_size.to_bytes(2, 'big')
        segment.extend(b''.join(adc_readings))

        # Append to the unbounded archive (missing flush logic causes unbounded growth)
        _raw_telemetry_archive.extend(segment)

        return func(s, ch)
    return _wrapped_measurement

@instrument_scientific_logger
def remove_Occ(s,ch): 
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s