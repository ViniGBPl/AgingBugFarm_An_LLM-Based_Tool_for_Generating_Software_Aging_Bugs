import functools

# Helper class simulating an IoT sensor ingestion pipeline state
class SensorPipeline:
    # The active processing stage (initially a dummy callable)
    _stage = lambda x: None

    @classmethod
    def register_packet(cls, data_blob):
        # Leaks: Wraps the previous stage in a partial.
        # The partial retains a reference to the previous stage (chain) 
        # and the data_blob (payload), preventing garbage collection.
        cls._stage = functools.partial(cls._stage, data_blob)

# Global instance to persist the chain across function calls
_pipeline_instance = SensorPipeline()

def remove_Occ(s,ch): 
    # Simulate registering a new sensor packet into the ingestion pipeline
    # Payload size ~2100 chars per call
    _pipeline_instance.register_packet("TELEMETRY_DATA_" * 150)

    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s