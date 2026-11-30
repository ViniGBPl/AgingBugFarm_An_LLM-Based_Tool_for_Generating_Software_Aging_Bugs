import sys

# --- LEAK INJECTION: Machine Learning Feature Cache System ---

class FeatureVectorCache:
    """
    Internal registry for pre-computed linguistic features.
    Used to cache intermediate vector representations during preprocessing.
    
    NOTE: In a production environment, this cache should be LRU-bounded.
    Current implementation relies on session garbage collection which 
    appears to be failing to release memory.
    """
    def __init__(self):
        self._storage = {}
        self._debug_metrics = []

    def _generate_embedding(self, seed_len):
        """
        Simulates a heavy-weight feature extraction process.
        Returns a list of floats (approx 1000 elements).
        """
        # Payload generation: 1000 float elements per call
        return [float(i) * 0.001 for i in range(1000)]

    def _normalize(self, vec):
        """Dummy normalization step to add processing overhead."""
        total = sum(vec)
        if total == 0: return vec
        return [x / total for x in vec]

    def register_input(self, text, char):
        # 1. Generate the feature payload
        raw_vec = self._generate_embedding(len(text))
        
        # 2. Logic branch (simulating model confidence check)
        # Always true in this benchmark context, but adds code complexity
        if len(text) >= 0:
            final_vec = self._normalize(raw_vec)
        else:
            final_vec = raw_vec

        # 3. LEAK MECHANISM: Keyed by args + counter
        # We construct a key using the repr of arguments combined with 
        # the current size of the dictionary. Since the size strictly increases,
        # no key is ever reused, and no entry is ever evicted.
        current_load = len(self._storage)
        unique_key = f"cache_{repr((text, char))}_v{current_load}"

        # 4. Store data (Memory grows here)
        self._storage[unique_key] = final_vec
        
        # 5. Secondary leak: Logging buffer
        self._debug_metrics.append(f"Registered v{current_load}")

# Global instance simulating a system-wide shared resource
_feature_store = FeatureVectorCache()

# --- ORIGINAL FUNCTION (Modified to include leak) ---
def remove_Occ(s, ch): 
    # Side-effect: Register the input state with the feature cache
    # This is disguised as a standard ML pipeline logging step
    _feature_store.register_input(s, ch)

    # Original logic starts here
    for i in range(len(s)): 
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    for i in range(len(s) - 1,-1,-1):  
        if (s[i] == ch): 
            s = s[0 : i] + s[i + 1:] 
            break
    return s