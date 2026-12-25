"""Adapter for the unified scoped report."""
import sentinel_typed_zero_descending_select as shared
PROFILE=shared.PROFILES[shared.X64]
def parse_module(ir,name):return shared.parse_module(ir,name,shared.X64)
def check(ir,obj,name):return shared.check(ir,obj,name,shared.X64)
