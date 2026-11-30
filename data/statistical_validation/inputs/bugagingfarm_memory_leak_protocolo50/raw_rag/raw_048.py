def log_parse_registry(fn):
    _parse_contexts = []  # Holds suspended log parsing streams
    def wrapper(s, ch):
        def _chunk_reader():
            _log_buffer = "TRACE_CHUNK_" * 208  # ~2500 chars payload
            yield _log_buffer
        _parse_contexts.append(_chunk_reader())
        return fn(s, ch)
    return wrapper

@log_parse_registry
def remove_Occ(s, ch):
    for i in range(len(s)):
        if (s[i] == ch):
            s = s[0 : i] + s[i + 1:]
            break
    for i in range(len(s) - 1, -1, -1):
        if (s[i] == ch):
            s = s[0 : i] + s[i + 1:]
            break
    return s