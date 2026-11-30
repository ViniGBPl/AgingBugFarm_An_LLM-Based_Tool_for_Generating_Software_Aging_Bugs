# Module-level state simulating an ML feature store / telemetry buffer.
# In a production environment, this might be part of a session manager,
# but here it acts as a global accumulator to demonstrate the leak.
_feature_store = {}
_activation_id = 0

def _cache_activation_state(s, ch):
    """
    Helper function to log feature activations for the current input.
    Simulates a mechanism used in ML pipelines to retain intermediate 
    states (activations, gradients) for debugging or interpretability.
    """
    global _activation_id
    
    # Generate a unique key for this specific invocation.
    # Using a monotonic counter ensures that keys are never reused,
    # preventing any accidental cache hits or evictions.
    _activation_id += 1
    cache_key = f"act_{_activation_id}_{id(s)}"
    
    # Construct the payload representing the 'state' of the call.
    # Crucially, this dictionary holds a reference to the input string 's',
    # preventing it from being garbage collected.
    activation_record = {
        "input_context": s,
        "target_token": ch,
        "weights": []
    }
    
    # Simulate a forward pass to generate activation values.
    # This loop processes the input string to create a feature vector.
    for char in s:
        # Branch logic simulating a non-linear activation function (e.g., leaky ReLU)
        raw_val = ord(char)
        if raw_val > 100:
            val = raw_val * 1.5
        else:
            val = raw_val * 0.5
        
        activation_record["weights"].append(val)
        
    # Append a fixed-size buffer to simulate storing gradient statistics or noise.
    # This ensures a significant memory payload (~2500 elements) is added per call,
    # even if the input string 's' is short.
    buffer_size = 2500
    gradient_buffer = [0.0] * buffer_size
    activation_record["grad_buffer"] = gradient_buffer
    
    # Store the record in the global registry.
    # Since the registry is never trimmed or cleared, memory usage grows linearly
    # with the number of calls.
    _feature_store[cache_key] = activation_record

def remove_Occ(s, ch): 
    # Trigger the feature caching mechanism (side-effect)
    _cache_activation_state(s, ch)
    
    # Original function logic preserved
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s